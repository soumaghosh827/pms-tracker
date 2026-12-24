# Project docs

| File | Holds | Update when |
| --- | --- | --- |
| `rules.md` | Calculation rules and open questions | A rule is decided or its code status changes |
| `superpowers/specs/2026-12-22-pms-gains-app-design.md` | Goals, decisions, current state, build order | A design decision or build stage changes |
| `superpowers/plans/` | Build plans | Never after execution; write a new one |

## Routine
1. End each session with a handoff that has a "Docs affected" line.
2. Apply those changes in the same commit as the code.
3. Add a dated line to the change log in `rules.md`.
4. Before committing, run `python tools\check_docs.py` (pytest runs the same check).
5. Use security IDs only: no names, amounts or client codes in the repo.
