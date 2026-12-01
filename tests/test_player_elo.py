import asyncio

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

import player_elo


def profile(display_name, rating, *characters):
    return {"display_name": display_name, "season_elo": rating,
            "characters": [{"name": name} for name in characters]}


@pytest.mark.asyncio
@pytest.mark.parametrize(("pages", "expected"), [
    ([[profile("Test Player", 1900, "Test Player")]], 1900),
    ([[profile("Ｔest Player", 1900)]], 1900),
    ([[profile("Other", 1720, "TEST PLAYER")]], 1720),
    ([[profile("Test Player Two", 2100)], [profile("Test Player", 1660)]], 1660),
    ([[profile("Test Player", 1900)], [profile("Other", None, "Test Player")]], 1500),
    ([[profile("Test Player Two", 2100)]], 1500),
    ([[profile("Test Player", None)]], 1500),
    ([[profile("Test Player", True)]], 1500),
    ([[]], 1500),
])
async def test_public_directory_lookup(monkeypatch, pages, expected):
    requests = []

    async def directory(request):
        requests.append(dict(request.query))
        page = int(request.query["page"])
        return web.json_response({
            "directory_elo_period": "all",
            "directory_page": {"offset": page, "total": sum(map(len, pages))},
            "recorded": pages[page],
            "demo": [profile("Test Player", 999)],
        })

    app = web.Application()
    app.router.add_get("/api/players/view-directory", directory)
    async with TestServer(app) as server:
        monkeypatch.setattr(player_elo, "DIRECTORY_URL",
                            str(server.make_url("/api/players/view-directory")))
        cache = player_elo.PlayerEloCache()
        cache.prefetch(" Test Player ")
        await cache._pending["test player"]
        assert cache.get("TEST PLAYER") == expected
    assert requests == [
        {"q": "test player", "period": "all", "elo": "carry", "page": str(page)}
        for page in range(len(pages))
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [asyncio.TimeoutError(), ValueError("invalid JSON"),
                                    player_elo.aiohttp.ClientConnectionError()])
async def test_failed_lookup_uses_default_and_can_retry(monkeypatch, failure):
    calls = []

    async def lookup(name):
        calls.append(name)
        if len(calls) == 1:
            raise failure
        return 1930

    now = [0]
    monkeypatch.setattr(player_elo, "fetch_elo", lookup)
    monkeypatch.setattr(player_elo, "monotonic", lambda: now[0])
    cache = player_elo.PlayerEloCache()
    cache.prefetch("One")
    await cache._pending["one"]
    assert cache.get("One") == 1500
    cache.prefetch("One")
    assert not cache._pending
    now[0] += 61
    cache.prefetch("One")
    await cache._pending["one"]
    assert cache.get("One") == 1930


@pytest.mark.asyncio
async def test_late_old_name_response_cannot_override_new_name(monkeypatch):
    old = asyncio.Event()
    calls = []

    async def lookup(name):
        calls.append(name)
        if name == "old":
            await old.wait()
            return 1900
        return 1230

    monkeypatch.setattr(player_elo, "fetch_elo", lookup)
    cache = player_elo.PlayerEloCache()
    cache.prefetch("Old")
    cache.prefetch(" OLD ")
    cache.prefetch("New")
    assert cache.get("New") == 1500
    await cache._pending["new"]
    old.set()
    await cache._pending["old"]
    assert calls.count("old") == 1
    assert cache.get("New") == 1230
