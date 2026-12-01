import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

import commands
import database
import draft_service as svc
import player_elo
from conftest import build_perfect_players
from views import DraftBoardView


def interaction(uid):
    return SimpleNamespace(
        guild=SimpleNamespace(id=1),
        user=SimpleNamespace(id=uid, display_name="User", guild_permissions=SimpleNamespace(administrator=True)),
        response=AsyncMock(), followup=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_live_lobby_uses_current_names_without_waiting(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "draft.db"))
    monkeypatch.setattr(svc, "guild_states", {})
    monkeypatch.setattr(svc, "players", {})
    monkeypatch.setattr(svc, "queue_lobby_full_notification", Mock())
    monkeypatch.setattr(svc, "post_new_draft_board", AsyncMock())
    monkeypatch.setattr(svc, "notify_drafted_players", AsyncMock(return_value=[]))
    generate = Mock(wraps=svc.generate_random_teams)
    monkeypatch.setattr(svc, "generate_random_teams", generate)
    release = asyncio.Event()

    async def lookup(name):
        if name == "new name":
            return 1805
        await release.wait()
        return 1900

    monkeypatch.setattr(player_elo, "fetch_elo", lookup)
    cache = player_elo.PlayerEloCache()
    monkeypatch.setattr(svc, "player_elo", cache)
    database.init_db()
    for uid, player in build_perfect_players().items():
        database.save_player(uid, "User", player["ign"], player["roles"])
    database.save_player(17, "Waiting", "Waiter", ["Midline"])
    database.save_player(18, "Other", "Outside Lobby", ["Midline"])
    database.save_lobby_state_to_db(1, list(range(2, 15)), [], None)
    svc.load_lobby_state(1)
    assert set(database.signed_player_names()) == {f"Player {uid}" for uid in range(2, 15)}

    assert await svc.signup_player(interaction(1))
    assert svc.add_player(1, 15, "lobby")[0]
    assert svc.add_player(1, 16, "waiting")[0]
    assert await svc.signup_player(interaction(17))
    assert set(cache._pending) == {"player 1", "player 15", "player 16", "waiter"}
    state = svc.get_state(1)
    assert set(state.lobby) == set(range(1, 17)) and state.waiting_room == [17]
    assert "Waiter" in database.signed_player_names()
    assert "Outside Lobby" not in database.signed_player_names()

    client = discord.Client(intents=discord.Intents.none())
    tree = discord.app_commands.CommandTree(client)
    commands.register_player_commands(SimpleNamespace(tree=tree))
    rename = interaction(1)
    await tree.get_command("name").callback(rename)
    modal = rename.response.send_modal.await_args.args[0]
    await modal.save_callback(rename, "New Name")
    await cache._pending["new name"]
    assert await svc.vote_player(interaction(1), "random", "Random")
    generate.assert_not_called()
    monkeypatch.setattr(svc, "get_guild_player_weights", Mock(side_effect=AssertionError))
    button = DraftBoardView(svc.get_view_context).start_draft_button
    await button.callback(interaction(1))
    generate.assert_called_once()
    assert generate.call_args.kwargs["player_elos"] == {
        uid: 1805 if uid == 1 else 1500 for uid in state.lobby
    }
    assert len(state.final_team_a) == len(state.final_team_b) == 8
    assert state.last_balance_debug["elo_gap"] == 305
    assert "**Team Elo gap:** 305" in state.draft_result
    assert database.get_draft_count(1) == 1
    assert not release.is_set()
    release.set()
    await asyncio.gather(*cache._pending.values())
    assert cache.get(svc.players[1]["ign"]) == 1805


@pytest.mark.asyncio
async def test_captain_vote_uses_existing_captain_path(monkeypatch):
    state = svc.GuildState()
    state.lobby = list(range(16))
    state.votes = {0: "captain", 1: "captain", 2: "random"}
    monkeypatch.setattr(svc, "get_state", lambda guild_id: state)
    monkeypatch.setattr(svc, "load_lobby_state", Mock())
    captain = AsyncMock()
    monkeypatch.setattr(svc, "start_captain_draft", captain)
    monkeypatch.setattr(svc.player_elo, "get", Mock(side_effect=AssertionError))
    click = interaction(1)
    await svc.run_startdraft(click)
    captain.assert_awaited_once_with(click)
