from app.unifi_sim import SimulatedController


class Site:
    def __init__(self, sid="jfmt", ssid="jfmt_guest"):
        self.id = sid
        self.ssid = ssid


def test_churn_removes_expired():
    clock = [1000.0]
    sim = SimulatedController(now=lambda: clock[0])
    sim.authorize_guest(Site(), "m1", 1)  # expires at 1060
    assert len(sim.list_clients(Site())) == 1
    clock[0] = 2000.0  # past expiry
    sim.churn_tick([Site()], min_per_site=0, max_per_site=8, join_prob=0, leave_prob=0)
    assert sim.list_clients(Site()) == []


def test_churn_maintains_minimum():
    sim = SimulatedController(now=lambda: 1000.0)
    # start empty; a tick must bring the site up to the minimum
    sim.churn_tick([Site()], min_per_site=2, max_per_site=8, join_prob=0, leave_prob=0)
    assert len(sim.list_clients(Site())) >= 2


def test_churn_respects_maximum():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.seed([Site()], per_site=8)
    for _ in range(50):
        sim.churn_tick([Site()], min_per_site=2, max_per_site=8, join_prob=1.0, leave_prob=0)
    assert len(sim.list_clients(Site())) <= 8


def test_churn_can_reduce_but_not_below_min():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.seed([Site()], per_site=5)
    for _ in range(50):
        sim.churn_tick([Site()], min_per_site=2, max_per_site=8, join_prob=0, leave_prob=1.0)
    assert len(sim.list_clients(Site())) >= 2


def test_churn_changes_population_over_ticks():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.seed([Site()], per_site=4)
    seen = set()
    for _ in range(30):
        sim.churn_tick([Site()], min_per_site=2, max_per_site=8, join_prob=0.7, leave_prob=0.5)
        seen.add(len(sim.list_clients(Site())))
    # population should vary across ticks, not stay frozen
    assert len(seen) > 1
