"""Run the guest and admin apps on separate ports in a single process.

Guest traffic → GUEST_PORT (no /admin routes exist there).
Admin traffic → ADMIN_PORT (full app). Firewall the admin port to your trusted
network so guests can never reach it.

Both apps share one DB connection and one in-process simulator, so state stays
consistent. Started via `python -m app.serve`.
"""
import asyncio
import logging

import uvicorn

from app.config import load_settings
from app.logging_setup import configure_logging
from app.main import create_split_apps

logger = logging.getLogger(__name__)


async def _serve():
    settings = load_settings()
    configure_logging(settings.log_dir)
    guest_app, admin_app = create_split_apps(settings)
    servers = [
        uvicorn.Server(uvicorn.Config(
            guest_app, host=settings.guest_bind, port=settings.guest_port,
            log_level="info")),
        uvicorn.Server(uvicorn.Config(
            admin_app, host=settings.admin_bind, port=settings.admin_port,
            log_level="info")),
    ]
    logger.info("Guest portal on %s:%d · Admin on %s:%d (firewall the admin port)",
                settings.guest_bind, settings.guest_port,
                settings.admin_bind, settings.admin_port)
    await asyncio.gather(*(s.serve() for s in servers))


def main():
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
