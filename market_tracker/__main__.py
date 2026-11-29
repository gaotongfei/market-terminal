import asyncio

import httpx

from .app import TrackerApp
from .providers import Binance, GoogleNews
from .watchlist import Watchlist, default_path


async def main() -> int:
    async with httpx.AsyncClient() as http:
        app = TrackerApp(Binance(http), GoogleNews(http), Watchlist(default_path()))
        await app.run_async()
        return app.return_code or 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
