import random

from hce.sprt import expected, verdict


def simulate(elo, seed, elo0=0, elo1=20, draws=0.4):
    """Sequential test on simulated pairs at a true Elo gap."""
    rng, p = random.Random(seed), expected(elo)
    scores = []
    while len(scores) < 20_000:
        for _ in range(12):
            pair = 0.0
            for _ in range(2):
                pair += 0.5 if rng.random() < draws else float(rng.random() < (p - draws / 2) / (1 - draws))
            scores.append(pair / 2)
        if d := verdict(scores, elo0, elo1)["decision"]:
            return d
    return None


def test_error_rates_are_near_five_percent():
    wrong0 = sum(simulate(0, s) != "elo0" for s in range(200)) / 200
    wrong1 = sum(simulate(20, 1000 + s) != "elo1" for s in range(200)) / 200
    assert wrong0 <= 0.09 and wrong1 <= 0.09
