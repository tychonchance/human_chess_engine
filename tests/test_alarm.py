import chess
import numpy as np
import torch

from hce.alarm import SIZES, Alarm, board_facts, changed, tree
from hce.data import pack


def packed(*boards):
    return np.frombuffer(b"".join(pack(b) for b in boards), np.uint8).reshape(-1, 33)


def test_the_network_sees_both_colours_alike():
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3")
    rows = torch.from_numpy(packed(b, b.mirror()).copy())
    for hidden in SIZES.values():
        model = Alarm(hidden, "cpu")
        torch.nn.init.normal_(model.layers[0].weight)
        one, two = model(rows, torch.tensor([False, True])).tolist()
        assert abs(one - two) < 1e-4


def test_board_facts_describe_the_move():
    before, after, facts = board_facts((b"4k3/8/8/3p4/8/8/8/3QK3 w - - 0 1", b"d1d5"))
    assert facts[0] and before == pack(chess.Board("4k3/8/8/3p4/8/8/8/3QK3 w - - 0 1")) and facts[9] == 1
    # the queen moves to where a pawn can take it: one man in danger, worth 9
    assert board_facts((b"4k3/8/2p5/8/8/8/8/3QK3 w - - 0 1", b"d1d5"))[2][2:5] == [1, 9, 1]


def test_changed_counts_the_inputs_to_update():
    b = chess.Board()
    boards = [b.copy()]
    for m in ("e4", "d5", "exd5", "Qxd5"):
        b.push_san(m)
        boards.append(b.copy())
    # e4 d5: two men moved, two inputs each. exd5 Qxd5: two pawns gone and the queen moved
    assert changed({}, np.array([2, 4]), packed(*boards)).tolist() == [4, 4]


def test_tree_finds_the_question_that_matters():
    rng = np.random.default_rng(0)
    a, b = rng.integers(0, 10, (2, 20_000))
    y = (rng.random(20_000) < np.where(a >= 7, 0.3, 0.02)).astype(float)
    price = {"a": np.full(20_000, 2.0), "b": np.full(20_000, 5.0)}
    share, cost, paths = tree({"a": a, "b": b}, price, y, np.ones(20_000, bool), 1)
    assert share[a >= 7].min() > 0.25 and share[a < 7].max() < 0.03 and set(cost) == {2.0} and len(paths) == 2


def test_the_players_checks_match_the_ones_measured():
    import json

    import pytest

    from hce import alarm, danger
    if not (alarm.SCORES.exists() and danger.NETWORK.exists()):
        pytest.skip("needs the broadcast data")
    d, scores = alarm.load(), np.load(alarm.SCORES)["2 units before"]
    k, _, _ = alarm.rows_known(d)
    i = np.random.default_rng(0).choice(len(k), 300, replace=False)
    boards = []
    for r in k[i]:
        b = chess.Board(d["fen"][r - 1].decode())
        b.push_uci(d["move"][r - 1].decode())
        boards.append(b)
    assert np.corrcoef([danger.network(b) for b in boards], scores[i])[0, 1] > 0.995
    ask, _ = alarm.questions(d, k[i])
    paths = json.loads(danger.QUESTIONS.read_text())["paths"]
    for j, b in enumerate(boards):
        mine = {n: int(v[j]) for n, v in ask.items() if n != "half minutes a move left"}
        assert danger.answers(b) == mine
        assert sum(all((mine[n] < cut) == (word == "under") for n, word, cut in p) for p, _ in paths) == 1
