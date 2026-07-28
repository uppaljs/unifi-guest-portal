"""FastAPI application factory.

Two serving shapes share one code path:
- create_app(): a single combined app (guest + admin) for simple single-port runs.
- create_split_apps(): a guest app (no /admin) and an admin app (full), sharing the
  same DB + simulator, so the admin surface can be bound to a separate, firewalled
  port. See app/serve.py.
"""
import asyncio
import contextlib
import logging
import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import config, crypto, db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

templates = Jinja2Templates(directory="app/templates")


async def _churn_loop(app, interval: int):
    """Periodically churn simulated clients so the admin view feels alive."""
    from app import models
    while True:
        await asyncio.sleep(interval)
        try:
            sites = models.list_sites(app.state.conn, app.state.cipher)
            app.state.sim.churn_tick(sites)
        except Exception as e:  # never let the timer die
            logger.warning("sim churn tick failed: %s", e)


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI):
    task = None
    settings = app.state.settings
    if getattr(app.state, "run_churn", False) and app.state.sim is not None \
            and settings.sim_churn_seconds > 0:
        task = asyncio.create_task(_churn_loop(app, settings.sim_churn_seconds))
        logger.info("Auto-churn every %ds.", settings.sim_churn_seconds)
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def _build_core(settings):
    """Create the shared resources (DB, cipher, simulator) exactly once."""
    cipher = crypto.make_cipher(settings.encryption_key)
    db_dir = os.path.dirname(settings.db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = db.connect(settings.db_path)
    db.init_schema(conn)
    if config.seed_if_empty(conn, cipher):
        logger.info("Seeded DB from environment (first boot).")

    from app import unifi
    sim = None
    if settings.simulate:
        from app import models
        from app.unifi_sim import SimulatedController, SqliteSimStore
        sim = SimulatedController(store=SqliteSimStore(conn))
        if sim.is_empty():
            sim.seed(models.list_sites(conn, cipher), per_site=3)
        logger.info("UniFi SIMULATION mode enabled.")
    unifi.use_simulator(sim)
    return {"settings": settings, "cipher": cipher, "conn": conn, "sim": sim}


def _apply_core(app: FastAPI, core: dict, *, run_churn: bool):
    app.state.settings = core["settings"]
    app.state.templates = templates
    app.state.cipher = core["cipher"]
    app.state.conn = core["conn"]
    app.state.sim = core["sim"]
    app.state.run_churn = run_churn
    app.mount("/static", StaticFiles(directory="app/static"), name="static")

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}


def _guest_router():
    from app.guest import router
    return router


def _admin_router():
    from app.admin.routes import router
    return router


def _register_errors(app):
    from app.guest import register_error_handlers
    register_error_handlers(app)


def create_app(settings=None) -> FastAPI:
    """Single combined app (guest + admin) on one port."""
    settings = settings or config.load_settings()
    core = _build_core(settings)
    app = FastAPI(lifespan=_lifespan)
    _apply_core(app, core, run_churn=True)
    app.include_router(_admin_router())
    app.include_router(_guest_router())
    _register_errors(app)
    return app


def create_split_apps(settings=None):
    """Return (guest_app, admin_app) sharing one DB + simulator.

    guest_app serves only guest routes (no /admin → guests get 404).
    admin_app serves the full app (admin + guest routes, for branding previews).
    Churn runs once, on the guest app.
    """
    settings = settings or config.load_settings()
    core = _build_core(settings)

    guest_app = FastAPI(lifespan=_lifespan)
    _apply_core(guest_app, core, run_churn=True)
    guest_app.include_router(_guest_router())

    admin_app = FastAPI()
    _apply_core(admin_app, core, run_churn=False)
    admin_app.include_router(_admin_router())
    admin_app.include_router(_guest_router())

    _register_errors(guest_app)
    _register_errors(admin_app)
    return guest_app, admin_app


# Module-level app for `uvicorn app.main:app` (single-port).
app = create_app() if os.environ.get("PORTAL_ENCRYPTION_KEY") else None
