import gzip

import chess
import numpy as np

from hce import data

GAME = """[Event "t"]
[Result "1-0"]

1. e4 {book} e5 {book} 2. Nf3 {+0.31/20 1.2s} Nc6 {-0.28/19 1.1s} 3. Bc4 {+0.35/22 1s}
Bc5 {-0.30/21 1s} 4. O-O {+0.40/20 1s} Nf6 {+M12/30 1s} 5. d3 {-12.50/9 0.1s, note} 1-0

"""


def test_pack_round_trip():
    b = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQ1RK1 b kq - 0 5")
    codes, white = data.unpack(np.frombuffer(data.pack(b), np.uint8).reshape(1, 33))
    assert not white[0]
    for sq in chess.SQUARES:
        p = b.piece_at(sq)
        assert codes[0, sq] == (p.piece_type + (0 if p.color else 6) if p else 0)


def test_fishtest_comments_mates_and_book_moves():
    _, text = next(data.pgn_games(iter(GAME.splitlines(True))))
    moves = data.scored_moves(text)
    assert [m for m, _ in moves] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "O-O", "Nf6", "d3"]
    assert [s for _, s in moves] == [None, None, 31, -28, 35, -30, 40, None, -1250]


def test_castling_without_its_check_suffix():
    b = chess.Board("5k2/8/8/8/8/8/8/4K2R w K - 0 1")  # O-O gives check
    for san in ("O-O", "O-O+", "O-O#"):
        assert data.parse_san(b, san).uci() == "e1g1"


def test_fishtest_file(tmp_path):
    f = tmp_path / "x.pgn.gz"
    f.write_bytes(gzip.compress((GAME * 3).encode()))
    r = data.fishtest(f, "x", tmp_path)
    assert r["games"] == 3 and r["unreadable_games"] == 0 and r["positions"] == 12
    assert data.fishtest(f, "x", tmp_path).get("skipped")


def test_lichess_movetext():
    assert data.sans("1. e4 { [%eval 0.1] [%clk 0:03:00] } 1... e5 $1 2. Nf3?! Nc6 1-0") == ["e4", "e5", "Nf3", "Nc6"]


def test_split_is_stable_and_near_its_shares():
    s = [data.split_of(f"g{i}") for i in range(20_000)]
    assert s == [data.split_of(f"g{i}") for i in range(20_000)]
    assert abs(s.count("test") / 20_000 - 0.05) < 0.01 and abs(s.count("val") / 20_000 - 0.05) < 0.01


def test_fishtest_dates_skip_gaps():
    have = ["25-02-20", "25-03-01", "25-03-18", "25-03-29", "26-12-25", "LICENSE"]
    assert data.fishtest_dates(have) == ["25-03-01", "25-03-18", "25-03-29"]
