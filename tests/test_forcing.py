import chess

from hce.forcing import attacks, is_forcing, mates


def forcing(fen, move):
    return is_forcing(chess.Board(fen), chess.Move.from_uci(move))


def test_checks_captures_and_threats_force_and_quiet_moves_do_not():
    start = chess.STARTING_FEN
    assert not forcing(start, "g1f3")
    assert forcing("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "g1f3")  # attacks an undefended pawn
    assert forcing("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "e4d5")  # captures
    assert forcing("4k3/8/8/8/8/8/8/R3K3 w - - 0 1", "a1a8")  # checks
    assert forcing("4k3/8/8/8/8/8/P7/4K1NR w - - 0 1", "h1h7") is False  # no check, nothing to win


def test_a_threat_of_mate_forces():
    fen = "6k1/5ppp/8/8/8/8/8/1R4K1 w - - 0 1"  # already threatens Rb8, so another move makes no new threat
    assert mates(chess.Board(fen), chess.WHITE) and not forcing(fen, "g1f1")
    assert forcing("6k1/5ppp/8/8/8/8/3P4/2R3K1 b - - 0 1", "g7g6") is False
    assert forcing("6k1/5ppp/8/8/8/7P/8/R5K1 w - - 0 1", "g1h2") is False
    assert forcing("6k1/5ppp/8/8/7P/8/R7/6K1 w - - 0 1", "h4h5") is False
    assert forcing("6k1/1p3ppp/8/8/8/2n5/8/1RB3K1 w - - 0 1", "b1b7")  # a capture that also threatens mate


def test_attacks_count_both_sides_and_material():
    assert attacks(chess.STARTING_FEN.encode()) == (0, 0)
    assert attacks(b"rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2") == (2, 0)
    assert attacks(b"4k3/8/8/3p4/4P3/8/8/R3K3 w - - 0 1") == (2, 5)
