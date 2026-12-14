# Results: Sepsis Cases log

The `sepsis.csv` log works. Output is saved in
`results/sepsis.json`.

```powershell
.venv\Scripts\python decompose.py sepsis.csv --time "Complete Timestamp" --out results\sepsis.json
```

## Log

- 13,152 events, 783 cases, 16 activities.
- 16.8 steps per case on average (min 4, max 185);
- In 88% of cases at least one activity is repeated (for example CRP and Leucocytes
  are measured many times, and patients come back to the ER with "Return ER").
- 40 pairs of activities with transitions in both directions and 5 self-loops.
- Every case is a different variant (783 variants), a real "spaghetti" process.


## Default settings (3 modules, about 7% compression gain)

| Module | Activities | Interpretation |
|---|---|---|
| 3 | ER Registration, ER Triage, ER Sepsis Triage | **ER admission** |
| 1 | Leucocytes, CRP, LacticAcid, IV Antibiotics, IV Liquid, Admission NC, Admission IC | **Treatment and tests** |
| 2 | Release A–E, Return ER (+ START/END) | **Discharge and return to the ER** |

Each group has a meaningful medical name, and the split follows a patient's stay:
admission → treatment → discharge.

## `--markov-time 0.5` (11 modules)

Smaller groups that also make sense:

- blood tests: Leucocytes, CRP, LacticAcid,
- triage: ER Triage, ER Sepsis Triage,
- IV treatment: IV Antibiotics, IV Liquid,
- discharge with return: Release A, Return ER,
- the rest (ward admissions, rare discharge types) are single activities.

These small groups nest well inside the three large ones, which is a good sign for a
multi-level hierarchy later.

## Limitations

- **The hierarchy is flat: only one module level.** Infomap did not build subgroups
  on its own, even though good subgroups exist (see `--markov-time 0.5`).
- **Many entries and exits in the "Treatment" module (7 each).** This is typical for a
  spaghetti process: a patient enters and leaves treatment in many different ways.
- **START/END end up in the discharge module.** Here it makes sense, because discharge
  ends the process, but they should be hidden in the presentation.
- **One case is skipped when reading the CSV.** Case IDs are letters, and one case is
  called "NA", which pandas reads as a missing value by default, so its 24 events are
  dropped.
