import chess
import numpy as np

from hce.captures import settle, swap, winning
from hce.data import pack_tree, tree_requests


def moves(fen):
    return [m.uci() for m, _ in settle(chess.Board(fen)) if m]


def test_swap_counts_both_sides_and_lets_either_stop():
    defended = chess.Board("4k3/2p5/3p4/8/8/8/3Q4/4K3 w - - 0 1")
    assert swap(defended, chess.D6) == 0          # queen takes a defended pawn
    loose = chess.Board("4k3/8/3n4/8/8/8/3R4/4K3 w - - 0 1")
    assert swap(loose, chess.D6) == 3
    traded = chess.Board("4k3/2p5/3r4/8/8/8/3R4/4K3 w - - 0 1")
    assert swap(traded, chess.D6) == 0            # rook for rook
    assert winning(traded) == (None, 1)


def test_settle_follows_winning_captures_for_both_sides():
    assert moves("4k3/8/3n4/8/8/8/3R4/4K3 w - - 0 1") == ["d2d6"]
    # White wins a knight, then Black's bishop takes the loose rook elsewhere.
    assert moves("4k3/8/3n2b1/8/8/8/3R4/1R2K3 w - - 0 1") == ["d2d6", "g6b1"]
    pinned = "4r1k1/8/8/8/3n4/8/4R3/4K3 b - - 0 1"
    assert moves(pinned)[0] == "d4e2"
    board = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert settle(board) == [(None, 0)]


def test_pack_tree_marks_ends_and_stores_quiet_positions(tmp_path):
    # 1.Qh5xf7 is mate; the other candidates leave one reply each.
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    row = {"fen": fen, "moves": [], "rating": 1500, "split": "val", "game": "x",
           "top": [["h5f7", 0.5], ["h5h4", 0.2], ["b1c3", 0.1]], "scores": [900, 0, -800]}
    assert [r["moves"] for r in tree_requests([row])] == [["h5f7"], ["h5h4"], ["b1c3"]]
    replies = [{"top": []}, {"top": [["d7d6", 0.9]]}, {"top": [["f6h5", 0.9]]}]
    pack_tree([row], replies, tmp_path / "t.npz")
    z = np.load(tmp_path / "t.npz")
    assert z["end"][0].tolist() == [[1, 3, 3], [0, 3, 3], [0, 3, 3]]
    assert z["leaf"][0, 1, 0].any() and not z["leaf"][0, 1, 1].any()
    assert (tmp_path / "t.val.jsonl").read_text().count("\n") == 1
