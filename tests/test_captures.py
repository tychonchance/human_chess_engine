import chess
import numpy as np

from hce.calc import MaxCalculation, Settings, pattern_seconds
from hce.captures import settle, swap, winning
from hce.cost import Ledger
from hce.data import deep_lines, pack_deep, pack_tree, tree_requests
from hce.evaluators import make_evaluator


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


def test_trainer_values_a_calculation_as_the_player_would(tmp_path):
    """The trainer's value of a candidate is the worst of its replies, from the
    player's side, and matches the evaluator on the stored positions."""
    import torch

    from hce.data import unpack
    from hce.train import LinearModel, Trees, choice_losses, designs, tensors

    white = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    black = chess.Board(white).mirror().fen()
    flip = lambda m: chess.Move(chess.square_mirror(chess.parse_square(m[:2])), chess.square_mirror(chess.parse_square(m[2:]))).uci()  # noqa: E731
    top, replies = [["h5f7", .5], ["h5h4", .2], ["b1c3", .1]], [[], ["d7d6", "f8e7"], ["f6h5"]]
    rows, answers = [], []
    for fen, f in ((white, lambda m: m), (black, flip)):
        rows.append({"fen": fen, "moves": [], "rating": 1500, "split": "train", "game": "x",
                     "top": [[f(m), p] for m, p in top], "scores": [900, 0, -800]})
        answers += [{"top": [[f(m), .3] for m in r]} for r in replies]
    pack_tree(rows, answers, tmp_path / "calc_0000.npz")
    trees = Trees(tmp_path, "train")
    torch.manual_seed(0)
    model = LinearModel(designs()["p2-full"])
    for p in model.parameters():
        torch.nn.init.normal_(p, std=20.0)
    v = trees.values(model, np.array([0, 1]))
    assert v[0, 0] == 3000 and torch.allclose(v[0], v[1], atol=0.05)     # colours are treated alike
    codes, _ = unpack(trees.a["leaf"][0, 1, :2])
    each = model(*tensors((codes, trees.a["features"][0, 1, :2])))
    assert torch.isclose(v[0, 1], each.min(), atol=0.05)
    good, bad = (choice_losses(torch.tensor([x]), torch.tensor([[900., 0., -800.]]))[1] for x in ([900., 0., -800.], [-800., 0., 900.]))
    assert good < 0.01 < bad


def test_calculation_scores_the_settled_position_and_charges_for_settling():
    # After 1.Kd1 Kf8 White takes the loose knight and Black takes the loose rook.
    board = chess.Board("4k3/8/3n2b1/8/8/8/3R4/1R2K3 w - - 0 1")
    ev, ledger = make_evaluator("material"), Ledger()
    line = [chess.Move.from_uci("e1d1"), chess.Move.from_uci("e8f8")]
    calc = MaxCalculation(ev, lambda played: [(line[len(played)], 1.0)], Settings(captures="settle"), ledger)
    got = calc.run(board, line[:1], line[0], (1, 1)).scores[line[0]]
    end = board.copy()
    for m in line:
        end.push(m)
    steps = settle(end)
    for m, _ in steps:
        if m:
            end.push(m)
    assert got == ev.evaluate(end) / ev.unit
    assert ledger.ops["scan_board"] == len(steps) and ledger.ops["count_exchange"] == sum(n for _, n in steps)
    assert pattern_seconds((3, 3), ev, 1.0, "settle") > pattern_seconds((3, 3), ev)


def test_pack_deep_counts_material_at_the_end_of_longer_lines(tmp_path):
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    row = {"fen": fen, "moves": [], "rating": 1500, "split": "val", "game": "x",
           "top": [["h5f7", 0.5], ["h5e5", 0.2], ["b1c3", 0.1]], "scores": [900, 0, -800]}
    replies = [{"top": []}, {"top": [["c6e5", 0.9]]}, {"top": [["f6h5", 0.9], ["g7g6", 0.1]]}]
    lines = [(j, reply) for _, _, j, reply in deep_lines([row], replies)]
    assert lines == [(1, "c6e5"), (2, "f6h5"), (2, "g7g6")]
    answers = [{"top": [["c4f7", 0.5]]}, {"top": [["g1f3", 0.5]]}, {"top": [["h5f7", 0.5]]}]
    pack_deep([row], replies, answers, tmp_path / "deep_0000.npz")
    mate, pawn_for_queen, queen = np.load(tmp_path / "deep_0000.npz")["material"][0]
    assert mate == 3000 and queen == -900
    assert pawn_for_queen == -900 + 100 - 300 + 100   # ...Nxe5 Bxf7+, and Black takes the bishop


def test_positional_score_is_added_once_per_candidate_and_matches_the_trainer(tmp_path):
    from hce.calc import INF
    from hce.evaluators import make_evaluator as load
    board = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    extra = load("weights/p2-trial-full.json")
    extra.limit = 200
    answers = {"e1g1": "f6e4", "d2d3": "f8c5", "b1c3": "f6e4"}
    moves = [chess.Move.from_uci(m) for m in answers]

    def propose(line):
        return [(chess.Move.from_uci(answers[line[0].uci()]), 1.0)]

    def run(positional, **kw):
        return MaxCalculation(load("material"), propose, Settings(captures="settle", **kw), Ledger(), positional).run(
            board, moves, moves[0], (3, 1)).scores
    plain, added = run(None, prune=False), run(extra, prune=False)
    for m in moves:
        end = board.copy()
        end.push(m)
        end.push(propose([m])[0][0])
        for x, _ in settle(end):
            if x:
                end.push(x)
        state = extra.start(end, extra.start(board).phase)
        assert added[m] - plain[m] == max(-200, min(200, extra.score(state) / extra.unit))
    extra.limit = INF
    assert run(extra, prune=False).keys() == added.keys()
