import random

import pytest

import draft_logic
from conftest import build_perfect_players


def test_8v8_balances_elo_with_every_player_on_their_first_choice():
    players = build_perfect_players()
    lobby = list(players)
    random.seed(41)
    original_a, _, _ = draft_logic.generate_random_teams(players, lobby)
    # This first role-perfect split stacks all eight above-average players.
    ratings = {uid: 1700 for uid, _ in original_a}
    random.seed(41)
    a, b, result = draft_logic.generate_random_teams(players, lobby, player_elos=ratings)
    for team in (a, b):
        assert all(role == players[uid]["roles"][0] for uid, role in team)
        assert sum(ratings.get(uid, 1500) for uid, _ in team) == 12800
    assert result["elo_gap"] == 0


def test_elo_cannot_buy_role_preferences():
    players = build_perfect_players()
    players[5]["roles"] = ["Frontline", "Midline"]
    players[8]["roles"] = ["Midline", "Heal Monk"]
    players[15]["roles"] = ["Midline"]
    players[15]["has_played_backline"] = True
    lobby = list(players)
    random.seed(26)
    a, _, roles_only = draft_logic.generate_random_teams(players, lobby)
    ratings = {uid: 6000 for uid, _ in a}
    random.seed(26)
    _, _, rated = draft_logic.generate_random_teams(players, lobby, player_elos=ratings)
    assert rated["score"] == roles_only["score"]


@pytest.mark.parametrize("size", range(2, 17))
def test_smaller_lobbies_ignore_elo_and_neutral_8v8_preserves_seeded_result(size):
    players = build_perfect_players()
    lobby = list(players)[:size]
    ratings = {uid: 1500 if size == 16 else 1250 + 40 * uid for uid in lobby}
    random.seed(33)
    original = draft_logic.generate_random_teams(players, lobby)
    random.seed(33)
    assert draft_logic.generate_random_teams(players, lobby, player_elos=ratings) == original
