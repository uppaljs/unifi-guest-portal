"""FastAPI application factory and guest-facing routes."""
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
    if app.state.sim is not None and settings.sim_churn_seconds > 0:
        task = asyncio.create_task(_churn_loop(app, settings.sim_churn_seconds))
        logger.info("Auto-churn every %ds.", settings.sim_churn_seconds)
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def create_app(settings=None) -> FastAPI:
    settings = settings or config.load_settings()

    app = FastAPI(lifespan=_lifespan)
    app.state.settings = settings
    app.state.templates = templates
    app.state.cipher = crypto.make_cipher(settings.encryption_key)

    # Ensure the DB directory exists, connect, init schema, seed once.
    db_dir = os.path.dirname(settings.db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = db.connect(settings.db_path)
    db.init_schema(conn)
    if config.seed_if_empty(conn, app.state.cipher):
        logger.info("Seeded DB from environment (first boot).")
    app.state.conn = conn

    # Optional in-process UniFi simulator (no real controller needed).
    from app import unifi
    app.state.sim = None
    if settings.simulate:
        from app import models
        from app.unifi_sim import SimulatedController, SqliteSimStore
        sim = SimulatedController(store=SqliteSimStore(conn))
        if sim.is_empty():  # only seed a fresh (unpersisted) simulation
            sim.seed(models.list_sites(conn, app.state.cipher), per_site=3)
        unifi.use_simulator(sim)
        app.state.sim = sim
        logger.info("UniFi SIMULATION mode enabled.")
    else:
        unifi.use_simulator(None)

    app.mount("/static", StaticFiles(directory="app/static"), name="static")

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    from app.admin.routes import router as admin_router
    app.include_router(admin_router)

    from app.guest import router as guest_router
    app.include_router(guest_router)

    return app


# Module-level app for `uvicorn app.main:app`
app = create_app() if os.environ.get("PORTAL_ENCRYPTION_KEY") else None
