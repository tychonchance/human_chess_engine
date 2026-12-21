"""The chunk commit rules, with a stand-in for fastchess."""
import json
import subprocess

import pytest

from hce import matches, players


@pytest.fixture
def spec(tmp_path, monkeypatch):
    monkeypatch.setattr(matches, "RAW", tmp_path)
    return matches.MatchSpec(run="t", a=players.maia(1500), b=players.stockfish_nodes(10), pairs=10)


def fake(monkeypatch, forfeits_by_attempt):
    calls = []
    def run(cmd, **kw):
        n = forfeits_by_attempt[min(len(calls), len(forfeits_by_attempt) - 1)]
        calls.append(n)
        out = next(a for a in cmd if a.startswith("file=") and a.endswith(".part")).removeprefix("file=")
        with open(out, "w") as f:
            for g in range(20):
                end = "time forfeit" if g < n else "normal"
                f.write(f'[Event "x"]\n[Result "1-0"]\n[Termination "{end}"]\n\n1-0\n\n')
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(matches, "provenance", lambda *a: {})
    return calls


def test_a_spoiled_chunk_is_replayed(spec, monkeypatch):
    calls = fake(monkeypatch, [5, 0])
    row = matches.play_chunk(spec, 0)
    assert calls == [5, 0] and row["time_forfeits"] == 0 and matches.finished(spec, 0)


def test_one_stubborn_forfeit_is_kept_but_many_are_not(spec, monkeypatch):
    fake(monkeypatch, [1])
    assert matches.play_chunk(spec, 0)["time_forfeits"] == 1
    fake(monkeypatch, [6])
    with pytest.raises(matches.Spoiled):
        matches.play_chunk(spec, 1)
    assert not matches.finished(spec, 1)


def test_rerun_plays_nothing_and_repairs_the_ledger(spec, monkeypatch):
    calls = fake(monkeypatch, [0])
    matches.play_chunk(spec, 0)  # committed, then "crashed" before its ledger row
    matches.run_match(spec, verbose=False)
    matches.run_match(spec, verbose=False)
    assert len(calls) == 1
    rows = [json.loads(x) for x in (matches.RAW / "t" / "ledger.jsonl").read_text().splitlines()]
    assert [r["chunk"] for r in rows] == [0]


def test_long_player_names_still_make_a_valid_folder():
    from hce import players
    from hce.matches import MatchSpec
    a, b = (players.hybrid(elo=1500, k=3, decider="calc", patterns="2x2x1/3x2x1/3x3x2", order=o, strategy="adaptive",
                           evaluator="weights/a-rather-long-name-for-an-evaluator.json", captures="settle") for o in ("1/2", "1/3"))
    ab, ba = MatchSpec("r", a, b, 1).dir.name, MatchSpec("r", b, a, 1).dir.name
    assert len(ab) < 255 and ab != ba and ab.split("__vs__") == ba.split("__vs__")[::-1]
