# human_chess_engine
Designing and experimental chess engine that can run in the human brain

## Setup

Needs macOS on Apple silicon, [uv](https://docs.astral.sh/uv/) and the Xcode command-line tools.

```bash
scripts/setup.sh --smoke
```

This builds a Python 3.12 virtual environment in `.venv` from `requirements.lock`, downloads the pinned Stockfish, fastchess, Ordo and opening book into `engines/` (checked against the SHA-256 in `config/engines.toml`), caches the Maia-3 weights, and plays a 10-game smoke match. Activate the environment with `source .venv/bin/activate`.

Maia-3 (AGPL-3.0) and Stockfish (GPL-3.0) run only as separate UCI programs; none of their source is in this repository. The `agpl/` folder holds a small AGPL-3.0 wrapper that runs Maia-3 and also reports its move probabilities; the MIT code uses it only over UCI.
