# AGPL-3.0 components

Code in this folder imports AGPL-3.0 software and is itself licensed under the GNU Affero General Public License, version 3 (see the `LICENSE` file in each subfolder). The rest of the repository is MIT-licensed and uses these components only as separate programs over UCI.

- `maia_policy/`: Maia-3 as a UCI engine that also prints its move probabilities, used for the critical-move trigger that simulates the player's own sense of difficulty. Agreed by Tycho on 6 December 2026. `maia_policy_batch.py` does the same for a file of positions, and `maia_policy_server.py` answers many players at once over a local socket; both are separate programs too.
