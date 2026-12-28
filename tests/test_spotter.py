import chess
import numpy as np
import torch

from hce.data import pack
from hce.spotter import figures, inputs, sums, with_attacks

FENS = ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 b - - 0 1")


def rows(*fens):
    return torch.from_numpy(np.frombuffer(b"".join(pack(chess.Board(f)) for f in fens), np.uint8).reshape(-1, 33).copy())


def test_attacks_are_counted_as_a_chess_board_counts_them():
    x = inputs(with_attacks(rows(*FENS)), True)[:, 772:].view(-1, 12, 64)
    for i, f in enumerate(FENS):
        b = chess.Board(f)
        b = b if b.turn else b.mirror()
        for plane in range(12):
            side, kind = plane < 6, plane % 6 + 1
            for sq in chess.SQUARES:
                assert x[i, plane, sq] == len(b.attackers(side, sq) & b.pieces(kind, side)), (f, plane, sq)


def test_seen_left_to_right_only_without_castling_rights():
    r = rows(*FENS)
    a, b = inputs(r, True), inputs(r, True, torch.tensor([True, True]))
    assert (a[0] == b[0]).all() and not (a[1] == b[1]).all() and a[1].sum() == b[1].sum()


def test_a_person_only_multiplies_what_is_on_the_board():
    r = rows(*FENS)
    used = (inputs(r, True) != 0).sum().item() / 2
    assert sums("linear", r.numpy()) == 3 * used
    assert used * 2 <= sums("2 units", r.numpy()) <= used * 2 + 6


def test_false_alarms_are_counted_when_95_percent_are_caught():
    lead = np.array([0.5] * 100 + [0.0] * 900 + [0.15] * 100)
    score = np.where(lead >= 0.2, 1.0, np.where(lead > 0.1, 0.9, np.arange(1100) % 10 / 10))
    f = figures(score, lead)
    assert f["clear"]["false alarms at 95% caught"] == 0 and f["clear"]["both"] == 1 and f["all"]["ranking"] == 1


def test_training_carries_on_after_an_interruption(tmp_path, monkeypatch):
    import pytest

    from hce import spotter
    monkeypatch.setattr(spotter, "NETS", tmp_path)
    monkeypatch.setattr(spotter, "SAVE", 2)
    monkeypatch.setattr(spotter, "quiet", lambda: np.arange(40) % 2 == 0)
    data, target = rows(*FENS * 20), torch.rand(40, 3)
    lead = np.arange(40) % 3 / 3
    calls = []

    def figures_until_stopped(*a):
        calls.append(1)
        if len(calls) == 5:
            raise KeyboardInterrupt
        return figures(*a)
    monkeypatch.setattr(spotter, "figures", figures_until_stopped)
    job = ("loop 16x6", data, target, data, lead, "cpu", 8, 8, 0.01)
    with pytest.raises(KeyboardInterrupt):
        spotter.train(*job)
    assert torch.load(tmp_path / "loop-16x6-40.half")["step"] == 4
    out = spotter.train(*job)
    assert out["steps"] == 8 and len(calls) == 5 + 4 + 1  # steps 5 to 8, then the final figures
    assert not list(tmp_path.glob("*.half")) and set(out["quiet"]) == set(out["all"])
