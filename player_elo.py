"""Background lookups of public GvG Report ratings for registered game names."""

import asyncio
import math
from time import monotonic
from unicodedata import normalize

import aiohttp

from config import DEFAULT_PLAYER_ELO


DIRECTORY_URL = "https://gvg.report/api/players/view-directory"


def _name_key(name):
    # Match the directory's NFKC, trim and lowercase search semantics.
    return normalize("NFKC", name).strip().lower()


async def fetch_elo(ign):
    """Search all result pages before accepting a unique exact profile or character."""
    name = _name_key(ign)
    params = {"q": name, "period": "all", "elo": "carry", "page": 0}
    offset = 0
    total = None
    match = None
    async with aiohttp.ClientSession() as session:
        while True:
            async with session.get(DIRECTORY_URL, params=params) as response:
                response.raise_for_status()
                data = await response.json()

            page = data["directory_page"]
            rows = data["recorded"]
            if data["directory_elo_period"] != "all" or page["offset"] != offset:
                return None
            if total is not None and total != page["total"]:
                return None
            total = page["total"]
            for profile in rows:
                names = [profile["display_name"], *(c["name"] for c in profile["characters"])]
                if any(_name_key(alias) == name for alias in names):
                    if match is not None:
                        return None
                    match = profile

            offset += len(rows)
            if offset == total:
                break
            if not rows or offset > total:
                return None
            params["page"] += 1

    rating = match.get("season_elo") if match else None
    if type(rating) in (int, float) and math.isfinite(rating):
        return rating
    return None


class PlayerEloCache:
    def __init__(self):
        self._entries = {}
        self._pending = {}
        self._slots = asyncio.Semaphore(4)

    def get(self, ign):
        # A late response can only populate its own name, even after a rename.
        return self._entries.get(_name_key(ign), (DEFAULT_PLAYER_ELO, 0))[0]

    def prefetch(self, ign):
        name = _name_key(ign)
        if not name or len(name) > 80 or name in self._pending:
            return
        if name in self._entries and self._entries[name][1] > monotonic():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._pending[name] = loop.create_task(self._refresh(name))

    async def _refresh(self, name):
        try:
            async with self._slots:
                rating = await asyncio.wait_for(fetch_elo(name), timeout=5)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError,
                TypeError, AttributeError, OverflowError):
            rating = None
        finally:
            self._pending.pop(name, None)

        # Retry misses and outages sooner. Bound memory across lobbies and renames.
        self._entries.pop(name, None)
        if len(self._entries) >= 1024:
            del self._entries[next(iter(self._entries))]
        ttl = 6 * 3600 if rating is not None else 60
        self._entries[name] = (
            rating if rating is not None else DEFAULT_PLAYER_ELO, monotonic() + ttl
        )
