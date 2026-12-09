# Cloud compute from Phase 1, on Modal

Status: proposed. Tycho asked on 9 December 2026 for cloud compute before Phase 5, because two-week local runs slow iteration and the laptop cannot stay on while he travels. This replaces the CLAUDE.md rule "Cloud: allowed after Phase 5".

Nearly all of the compute is many independent chess games, each using one CPU core for Maia-3 and one for Stockfish; network training is minutes on a laptop. So the deciding property is fanning out hundreds of single-core jobs that run unattended, not GPUs. We use Modal: Python functions fanned out over hundreds of containers, billed per second (about $0.05 per physical core-hour when checked in December 2026), running with the laptop closed. The same match code runs locally or on Modal, and results stay machine-independent because every search budget comes from the cost ledger or a fixed depth, never the clock.

## Considered Options

- **Google Colab**: one notebook VM with a few cores, 24-hour session cap even on paid plans, background execution only on Pro+. Good for interactive GPU work, little faster than the M2 for parallel matches.
- **Laptop only**: free, but multi-night runs and no runs while travelling.
