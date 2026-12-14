# Automated Decomposition of Process Models

Splits a Directly-Follows Graph (DFG) built from an event log into a hierarchy of
subprocesses using Infomap (the hierarchical map equation).

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```powershell
python decompose.py path\to\log.csv --out results\log.json
```

The CSV needs one row per event. Default column names are `Case ID`, `Activity`
and `Start Timestamp`; change them with `--case`, `--activity` and `--time`.

Useful options:

- `--min-share 0.05` drops transitions that make up less than 5% of an activity's outgoing flow (noise filter).
- `--markov-time 0.5` gives smaller, more detailed subprocesses; values above 1 give larger ones.
- `--seed` and `--trials` make results repeatable.

Run `python decompose.py --help` for all options.
