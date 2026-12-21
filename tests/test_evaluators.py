import chess

from hce.check_incremental import evaluators, shard


def test_incremental_equals_full():
    seen = shard((11, 400))
    assert not [k for k in seen if k.startswith("MISMATCH")]


def test_scores_are_colour_symmetric():
    board = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQ1RK1 b kq - 0 5")
    for ev in evaluators()[:4]:
        assert ev.evaluate(board) == -ev.evaluate(board.mirror())


def test_manual_alone_reproduces_the_score():
    import random
    from hce.interpret import Manual
    from hce.manual import write
    rng = random.Random(5)
    for ev in evaluators()[2:4]:
        manual, board = Manual(write(ev)), chess.Board()
        for _ in range(1500):
            if board.is_game_over():
                board = chess.Board()
            board.push(rng.choice(list(board.legal_moves)))
            assert manual.score(board.fen()) == ev.evaluate(board)
