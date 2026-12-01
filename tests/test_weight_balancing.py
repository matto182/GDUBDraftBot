import random

import pytest

import draft_logic
from conftest import build_perfect_players


@pytest.mark.parametrize("ratings", [None, {1: 2100, 7: 1200, 10: 1800}])
def test_8v8_ignores_saved_weights_even_when_extreme(ratings):
    players = build_perfect_players()
    lobby = list(players)
    random.seed(1001)
    original = draft_logic.generate_random_teams(players, lobby, player_elos=ratings)
    team_a, team_b, _ = original
    # The former extreme-weight rule would reject this exact split.
    weights = {uid: 500 for uid, _ in team_a[:2]}
    weights.update({uid: -500 for uid, _ in team_b[:2]})
    random.seed(1001)
    assert draft_logic.generate_random_teams(players, lobby, weights, player_elos=ratings) == original


def test_smaller_lobby_keeps_existing_weight_summaries():
    players = build_perfect_players()
    lobby = list(players)[:10]
    weights = {1: 200, 4: -50}
    a, b, info = draft_logic.generate_random_teams(players, lobby, weights)
    assert info["team_a_weight"] == sum(weights.get(uid, 0) for uid, _ in a)
    assert info["team_b_weight"] == sum(weights.get(uid, 0) for uid, _ in b)
