# Cloud compute from Phase 1, on Modal

Status: accepted by Tycho on 13 December 2026. He had asked on 9 December 2026 for cloud compute before Phase 5, because two-week local runs slow iteration and the laptop cannot stay on while he travels. This replaced the CLAUDE.md rule "Cloud: allowed after Phase 5".

Nearly all of the compute is many independent chess games, each using one CPU core for Maia-3 and one for Stockfish; network training is minutes on a laptop. So the deciding property is fanning out hundreds of single-core jobs that run unattended, not GPUs. We use Modal: Python functions fanned out over hundreds of containers, billed per second (about $0.06 per physical core-hour with 2 GiB of memory, checked 12 December 2026), running with the laptop closed. The same match code runs locally or on Modal, and results stay machine-independent because every search budget comes from the cost ledger or a fixed depth, never the clock.

## Considered Options

- **Google Colab**: one notebook VM with a few cores, 24-hour session cap even on paid plans, background execution only on Pro+. Good for interactive GPU work, little faster than the M2 for parallel matches.
- **Google Cloud Batch on Spot VMs**: the same fan-out at about $0.02-0.035 per physical core-hour (third-party price listing, us-central1), so roughly a half to a third of Modal's price. It needs more setup (project, billing, quota, storage, job definitions), and retrying preempted tasks must be switched on. At our volume (Phase 0's matches took about 250 core-hours) the saving is around $10 a run. Reconsider if Tycho has Google Cloud credits or spending regularly passes Modal's $30 monthly free credit; the runner should keep Modal-specific code in one module so that switching stays cheap.
- **Laptop only**: free, but multi-night runs and no runs while travelling.
