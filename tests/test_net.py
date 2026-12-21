"""Max's network: training and playing versions agree, and so does its file."""

import random

import chess
import numpy as np
import pytest
import torch

from hce.data import pack
from hce.evaluators import SmallNet, make_evaluator
from hce.net import Net, from_evaluator, to_evaluator


def boards(n, seed=0):
    rng, out = random.Random(seed), []
    while len(out) < n:
        b = chess.Board()
        for _ in range(rng.randint(0, 80)):
            if b.is_game_over():
                break
            b.push(rng.choice(list(b.legal_moves)))
        # Training infers castling rights from home squares.
        b = b.copy(stack=False)  # with a history, python-chess trusts the rights as set
        b.castling_rights = chess.BB_CORNERS
        b.castling_rights = b.clean_castling_rights()
        out.append(b)
    return out


def rows(bs):
    return torch.from_numpy(np.array([list(pack(b)) for b in bs], np.uint8))


def test_the_model_and_the_whole_number_evaluator_agree():
    torch.manual_seed(1)
    ev, bs = to_evaluator(Net(), "x"), boards(40)
    got = from_evaluator(ev).double()(rows(bs)).detach().numpy() * 250  # wdl_scale
    want = [ev.evaluate(b) / ev.unit for b in bs]
    assert got == pytest.approx(want, rel=1e-5, abs=0.01)
    assert max(abs(v) for r in ev.w1 for v in r) == 99


def test_material_plus_a_network_agrees_in_training_and_play():
    torch.manual_seed(2)
    ev, bs = to_evaluator(Net((4, 4), material=True), "x"), boards(40, 2)
    assert ev.numbers_held == 5
    got = from_evaluator(ev, material=True).double()(rows(bs)).detach().numpy() * 250
    want = [ev.evaluate(b) / ev.unit for b in bs]
    assert got == pytest.approx(want, abs=max(5, 20 * 0.5 / ev.unit))  # piece values are rounded
    for b in bs:
        for m in list(b.legal_moves)[:3]:
            after = b.copy()
            after.push(m)
            assert ev.score(ev.advance(ev.start(b), b, m)) == ev.evaluate(after)


def test_swapping_colours_matches_the_mirrored_position():
    m, bs = Net(), boards(20, 1)
    swap = torch.ones(20, dtype=torch.bool)
    direct = -m(rows([b.mirror() for b in bs]))
    assert torch.allclose(m(rows(bs), swap), direct, atol=1e-5)


def test_a_saved_network_loads_and_costs_only_active_units(tmp_path, monkeypatch):
    import json
    import hce.evaluators
    ev = to_evaluator(Net(), "x")
    (tmp_path / "n.json").write_text(json.dumps(ev.export()))
    monkeypatch.setattr(hce.evaluators, "ROOT", tmp_path)
    again = make_evaluator("n.json")
    b = chess.Board()
    assert isinstance(again, SmallNet) and again.evaluate(b) == ev.evaluate(b) and again.unit == ev.unit
    assert again.leaf_ops(again.start(b))["multiply"] <= ev.score_ops()["multiply"]
    assert 773 * 16 + 16 * 16 + 16 == 12640  # Max's count of weights
