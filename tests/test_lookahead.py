from hce.lookahead import backed_up


def test_each_side_picks_its_best_and_finished_lines_count():
    tree = {"next": {(7, "a"): [(7, "a", "x"), (7, "a", "y")], (7, "a", "x"): [(7, "a", "x", "p"), (7, "a", "x", "q")]},
            (7, "a"): 0.6, (7, "a", "x"): 0.5, (7, "a", "y"): 0.55, (7, "a", "x", "p"): 0.1, (7, "a", "x", "q"): 0.9}
    assert backed_up(tree, (7, "a"), 1) == 0.6
    assert backed_up(tree, (7, "a"), 2) == 0.5  # the opponent picks the worst for us
    assert backed_up(tree, (7, "a"), 3) == 0.55  # x now wins for us, so they play y, which ends the game
