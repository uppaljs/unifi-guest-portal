"""In-process UniFi controller simulator.

Holds per-site clients with stats that evolve over wall-clock time, so the whole
portal (guest auth → admin client view → kick/ban/extend/rename) works end-to-end
with no real controller. Enable with UNIFI_SIMULATE=true.

State optionally persists to SQLite (SqliteSimStore) so it survives restarts, and
an auto-churn timer (see churn_tick + app.main) makes clients come and go on their
own so the admin view feels alive. Exposes the same method surface as app.unifi.
"""
import math
import random
import time

_HOSTNAMES = ["Pixel-7", "iPhone", "Galaxy-S24", "MacBook-Air", "ThinkPad",
              "iPad-Pro", "OnePlus", "Surface", "Chromebook", "Echo-Dot"]
_NAMES = ["Guest", "Alex", "Sam", "Jordan", "Riley", "Casey", "Morgan", "Taylor"]

_FIELDS = ("mac", "name", "hostname", "ip", "ap_mac", "essid", "connected_at",
           "expires_at", "base_tx", "base_rx", "tx_rate", "rx_rate",
           "signal_base", "blocked")


def _rand_mac(rng) -> str:
    return "sim:" + ":".join(f"{rng.randint(0, 255):02x}" for _ in range(5))


class _Client:
    __slots__ = _FIELDS

    def __init__(self, mac, name, hostname, ip, ap_mac, essid, connected_at,
                 expires_at, base_tx, base_rx, tx_rate, rx_rate, signal_base, blocked):
        self.mac = mac
        self.name = name
        self.hostname = hostname
        self.ip = ip
        self.ap_mac = ap_mac
        self.essid = essid
        self.connected_at = connected_at
        self.expires_at = expires_at
        self.base_tx = base_tx
        self.base_rx = base_rx
        self.tx_rate = tx_rate
        self.rx_rate = rx_rate
        self.signal_base = signal_base
        self.blocked = blocked

    @classmethod
    def generate(cls, mac, essid, now, minutes, rng, name="", hostname=""):
        hn = hostname or rng.choice(_HOSTNAMES)
        return cls(
            mac=mac, name=name or hn, hostname=hn,
            ip=f"10.{rng.randint(0, 9)}.{rng.randint(0, 255)}.{rng.randint(2, 254)}",
            ap_mac=f"ap:{rng.randint(0, 99):02d}", essid=essid,
            connected_at=now, expires_at=now + minutes * 60,
            base_tx=rng.randint(0, 5_000_000), base_rx=rng.randint(0, 20_000_000),
            tx_rate=rng.randint(2_000, 60_000), rx_rate=rng.randint(20_000, 400_000),
            signal_base=rng.randint(-72, -42), blocked=False)

    def as_row(self):
        return {f: getattr(self, f) for f in _FIELDS}


class SqliteSimStore:
    """Persists simulated clients to the sim_clients table."""

    def __init__(self, conn):
        self.conn = conn

    def load(self) -> dict:
        out: dict[str, dict[str, _Client]] = {}
        for r in self.conn.execute("SELECT * FROM sim_clients").fetchall():
            c = _Client(
                mac=r["mac"], name=r["name"], hostname=r["hostname"], ip=r["ip"],
                ap_mac=r["ap_mac"], essid=r["essid"], connected_at=r["connected_at"],
                expires_at=r["expires_at"], base_tx=r["base_tx"], base_rx=r["base_rx"],
                tx_rate=r["tx_rate"], rx_rate=r["rx_rate"], signal_base=r["signal_base"],
                blocked=bool(r["blocked"]))
            out.setdefault(r["site_id"], {})[c.mac] = c
        return out

    def upsert(self, site_id, c: _Client):
        row = c.as_row()
        self.conn.execute(
            """INSERT INTO sim_clients
                 (site_id, mac, name, hostname, ip, ap_mac, essid, connected_at,
                  expires_at, base_tx, base_rx, tx_rate, rx_rate, signal_base, blocked)
               VALUES (:site_id,:mac,:name,:hostname,:ip,:ap_mac,:essid,:connected_at,
                  :expires_at,:base_tx,:base_rx,:tx_rate,:rx_rate,:signal_base,:blocked)
               ON CONFLICT(site_id, mac) DO UPDATE SET
                  name=excluded.name, ip=excluded.ip, ap_mac=excluded.ap_mac,
                  essid=excluded.essid, connected_at=excluded.connected_at,
                  expires_at=excluded.expires_at, base_tx=excluded.base_tx,
                  base_rx=excluded.base_rx, tx_rate=excluded.tx_rate,
                  rx_rate=excluded.rx_rate, signal_base=excluded.signal_base,
                  blocked=excluded.blocked""",
            {"site_id": site_id, **row, "blocked": int(row["blocked"])},
        )
        self.conn.commit()

    def delete(self, site_id, mac):
        self.conn.execute("DELETE FROM sim_clients WHERE site_id=? AND mac=?", (site_id, mac))
        self.conn.commit()

    def clear(self, site_id):
        self.conn.execute("DELETE FROM sim_clients WHERE site_id=?", (site_id,))
        self.conn.commit()


class SimulatedController:
    def __init__(self, now=time.time, seed=None, store=None):
        # seed=None → system entropy, so churn varies run to run (lively).
        self._now = now
        self._rng = random.Random(seed)
        self._store = store
        self._clients: dict[str, dict[str, _Client]] = store.load() if store else {}

    # --- internal ---
    def _bucket(self, site) -> dict:
        return self._clients.setdefault(site.id, {})

    def _save(self, site_id, c: _Client):
        if self._store:
            self._store.upsert(site_id, c)

    def _drop(self, site_id, mac):
        if self._store:
            self._store.delete(site_id, mac)

    def _snapshot(self, c: _Client) -> dict:
        elapsed = max(0.0, self._now() - c.connected_at)
        return {
            "mac": c.mac, "name": c.name, "hostname": c.hostname, "ip": c.ip,
            "ap_mac": c.ap_mac, "essid": c.essid, "uptime": int(elapsed),
            "tx_bytes": int(c.base_tx + c.tx_rate * elapsed),
            "rx_bytes": int(c.base_rx + c.rx_rate * elapsed),
            "signal": int(c.signal_base + 4 * math.sin(elapsed / 30.0)),
            "blocked": c.blocked, "expires_in": int(c.expires_at - self._now()),
            "_id": "sim-" + c.mac,
        }

    def is_empty(self) -> bool:
        return not any(self._clients.values())

    # --- ops mirroring app.unifi ---
    def authorize_guest(self, site, mac, minutes) -> bool:
        bucket = self._bucket(site)
        c = bucket.get(mac)
        if c is None:
            c = _Client.generate(mac, site.ssid, self._now(), minutes, self._rng)
            bucket[mac] = c
        else:
            c.expires_at = self._now() + minutes * 60
            c.blocked = False
        self._save(site.id, c)
        return True

    def extend_session(self, site, mac, minutes) -> bool:
        c = self._bucket(site).get(mac)
        if c is None:
            return False
        c.expires_at = self._now() + minutes * 60
        self._save(site.id, c)
        return True

    def unauthorize_guest(self, site, mac) -> bool:
        return self.disconnect_client(site, mac)

    def disconnect_client(self, site, mac) -> bool:
        existed = self._bucket(site).pop(mac, None) is not None
        if existed:
            self._drop(site.id, mac)
        return existed

    def ban_client(self, site, mac) -> bool:
        c = self._bucket(site).get(mac)
        if c:
            c.blocked = True
            self._save(site.id, c)
        return True

    def unban_client(self, site, mac) -> bool:
        c = self._bucket(site).get(mac)
        if c:
            c.blocked = False
            self._save(site.id, c)
        return True

    def rename_client(self, site, mac, name) -> bool:
        c = self._bucket(site).get(mac)
        if c is None:
            return False
        c.name = name
        self._save(site.id, c)
        return True

    def set_guest_name(self, site, mac, username, user_agent) -> None:
        from app.unifi import _device_type
        self.rename_client(site, mac, f"{username} {_device_type(user_agent)}")

    def list_clients(self, site, ssid=None) -> list[dict]:
        out = [self._snapshot(c) for c in self._bucket(site).values()]
        if ssid:
            out = [c for c in out if c["essid"] == ssid]
        return out

    # --- demo helpers ---
    def seed(self, sites, per_site=3) -> None:
        for site in sites:
            for _ in range(per_site):
                self.spawn_random(site)

    def spawn_random(self, site, minutes=1440) -> str:
        mac = _rand_mac(self._rng)
        name = self._rng.choice(_NAMES)
        c = _Client.generate(mac, site.ssid, self._now(), minutes, self._rng, name=name)
        # backdate so spawned clients already show some uptime/traffic
        c.connected_at = self._now() - self._rng.randint(60, 7200)
        self._bucket(site)[mac] = c
        self._save(site.id, c)
        return mac

    def clear(self, site) -> None:
        self._bucket(site).clear()
        if self._store:
            self._store.clear(site.id)

    # --- auto-churn: one tick of clients joining/leaving/expiring ---
    def churn_tick(self, sites, min_per_site=3, max_per_site=10,
                   join_prob=0.6, leave_prob=0.35) -> None:
        for site in sites:
            bucket = self._bucket(site)
            # expire timed-out clients
            for mac, c in list(bucket.items()):
                if c.expires_at <= self._now():
                    del bucket[mac]
                    self._drop(site.id, mac)
            # top up to the minimum
            while len(bucket) < min_per_site:
                self.spawn_random(site)
            # random leave (never below min)
            if len(bucket) > min_per_site and self._rng.random() < leave_prob:
                mac = self._rng.choice(list(bucket.keys()))
                del bucket[mac]
                self._drop(site.id, mac)
            # random join (never above max)
            if len(bucket) < max_per_site and self._rng.random() < join_prob:
                self.spawn_random(site)
