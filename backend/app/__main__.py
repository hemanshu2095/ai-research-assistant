"""Starts the server: python -m app"""

import asyncio
import logging
import sys

import uvicorn

from .config import get_settings
from .main import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    server = uvicorn.Server(
        # Open event streams would otherwise hold up a restart.
        uvicorn.Config(
            create_app(settings), host=settings.host, port=settings.port, timeout_graceful_shutdown=3
        )
    )
    # psycopg's async mode does not work with the default event loop on Windows.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(server.serve())


if __name__ == "__main__":
    main()
