"""
Decompose a process (event log) into a hierarchy of subprocesses with Infomap.

Pipeline:
    1. Read an event log from CSV (one row = one event).
    2. Build a Directly-Follows Graph (DFG): how often activity B directly
       follows activity A inside the same case.
    3. Add artificial START and END nodes and close the loop END -> START,
       so that the graph describes exactly the flow of cases recorded in the log.
    4. Run Infomap (hierarchical map equation) on this weighted, directed graph.
    5. Print the resulting hierarchy of subprocesses and save it as JSON.

Example:
    python decompose.py data/teleclaims.csv --out results/teleclaims.json
"""

import argparse
import json
from collections import defaultdict

import pandas as pd
from infomap import Infomap

# Names of the artificial nodes that mark the beginning and the end of every case.
START = "__START__"
END = "__END__"


# ---------------------------------------------------------------------------
# 1. Reading the event log
# ---------------------------------------------------------------------------

def load_log(path, case_col, activity_col, time_col):
    """Read the CSV and return a DataFrame sorted by case and time.

    Only the three columns we need are kept: case id, activity name, timestamp.
    """
    df = pd.read_csv(path)
    missing = [c for c in (case_col, activity_col, time_col) if c not in df.columns]
    if missing:
        raise SystemExit(f"Missing column(s) {missing}. Available: {list(df.columns)}")

    df = df[[case_col, activity_col, time_col]].dropna(subset=[case_col, activity_col])
    df.columns = ["case", "activity", "time"]
    df["time"] = pd.to_datetime(df["time"], errors="coerce")

    # A stable sort keeps the original file order for events with equal timestamps.
    return df.sort_values(["case", "time"], kind="stable")


# ---------------------------------------------------------------------------
# 2-3. Building the Directly-Follows Graph
# ---------------------------------------------------------------------------

def build_dfg(df):
    """Count directly-follows relations, including START/END and the END->START loop.

    Returns:
        edges: dict {(source_activity, target_activity): count}
        n_cases: number of cases in the log
    """
    edges = defaultdict(int)
    n_cases = 0

    for _, events in df.groupby("case", sort=False):
        trace = [START] + events["activity"].tolist() + [END]
        for a, b in zip(trace, trace[1:]):
            edges[(a, b)] += 1
        n_cases += 1

    # Loop closure: after a case ends, the next case starts. With this edge every
    # node has equal incoming and outgoing weight, so the edge weights are exactly
    # the flow of cases through the process (no artificial teleportation needed).
    edges[(END, START)] = n_cases
    return dict(edges), n_cases


def filter_rare_edges(edges, min_share):
    """Remove edges whose count is below `min_share` of the source node's outgoing count.

    This removes noise (rare, accidental transitions) before grouping.
    The END->START loop edge is always kept.
    """
    if min_share <= 0:
        return edges

    out_total = defaultdict(int)
    for (a, _), w in edges.items():
        out_total[a] += w

    return {
        (a, b): w
        for (a, b), w in edges.items()
        if (a, b) == (END, START) or w >= min_share * out_total[a]
    }


# ---------------------------------------------------------------------------
# 4. Running Infomap
# ---------------------------------------------------------------------------

def run_infomap(edges, flow_model, markov_time, seed, trials):
    """Run hierarchical Infomap on the DFG.

    Returns:
        paths: dict {activity: tuple path in the hierarchy}, e.g. (1, 2, 1) means
               top-level module 1 -> submodule 2 -> node 1
        result: the Infomap result object (codelength, number of levels, ...)
    """
    # Infomap works with integer node ids, so we map activity names to ids.
    names = sorted({n for edge in edges for n in edge})
    node_id = {name: i for i, name in enumerate(names)}

    im = Infomap(
        f"--flow-model {flow_model} --markov-time {markov_time} "
        f"--seed {seed} --num-trials {trials} --silent"
    )
    for (a, b), w in edges.items():
        im.add_link(node_id[a], node_id[b], w)

    result = im.run()
    paths = {names[node.node_id]: tuple(node.path) for node in result.nodes()}
    return paths, result


# ---------------------------------------------------------------------------
# 5. Building, scoring and printing the hierarchy
# ---------------------------------------------------------------------------

def build_tree(paths):
    """Turn Infomap paths into a nested tree of modules.

    Each module is a dict: {"id": "1.2", "children": [...], "activities": [...]}.
    The last number of a path is the position of the activity inside its module,
    so the module of an activity is its path without the last element.
    """
    root = {"id": "root", "children": {}, "activities": []}
    for activity, path in sorted(paths.items(), key=lambda kv: kv[1]):
        node = root
        for depth in range(1, len(path)):
            key = ".".join(map(str, path[:depth]))
            node = node["children"].setdefault(
                key, {"id": key, "children": {}, "activities": []}
            )
        node["activities"].append(activity)

    def finalize(node):
        node["children"] = [finalize(c) for c in node["children"].values()]
        return node

    return finalize(root)


def all_activities(module):
    """All activities inside a module, including those in its submodules."""
    acts = list(module["activities"])
    for child in module["children"]:
        acts += all_activities(child)
    return acts


def score_modules(module, edges):
    """Add entry/exit information to every module.

    A good subprocess has few entry and exit points (ideally one of each),
    like a block in a well-structured process model.
    """
    inside = set(all_activities(module))
    entries, exits = set(), set()
    flow_in = 0
    for (a, b), w in edges.items():
        if a not in inside and b in inside:
            entries.add(b)
            flow_in += w
        elif a in inside and b not in inside:
            exits.add(a)

    module["size"] = len(inside)
    module["entry_activities"] = sorted(entries)
    module["exit_activities"] = sorted(exits)
    module["cases_entering"] = flow_in

    for child in module["children"]:
        score_modules(child, edges)


def print_tree(module, indent=0):
    """Print the hierarchy to the console in a readable form."""
    pad = "  " * indent
    if module["id"] != "root":
        print(
            f"{pad}[Module {module['id']}] {module['size']} activities, "
            f"entries: {len(module['entry_activities'])}, "
            f"exits: {len(module['exit_activities'])}"
        )
    for child in module["children"]:
        print_tree(child, indent + 1)
    for activity in module["activities"]:
        print(f"{pad}  - {activity}")


# ---------------------------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", help="path to the event log (CSV)")
    parser.add_argument("--case", default="Case ID", help="case id column")
    parser.add_argument("--activity", default="Activity", help="activity column")
    parser.add_argument("--time", default="Start Timestamp", help="timestamp column")
    parser.add_argument("--min-share", type=float, default=0.0,
                        help="drop edges below this share of the source's outgoing flow (e.g. 0.05)")
    parser.add_argument("--flow-model", default="rawdir",
                        choices=["rawdir", "directed"],
                        help="rawdir: use DFG counts as flow (default); directed: PageRank-style flow")
    parser.add_argument("--markov-time", type=float, default=1.0,
                        help="detail level: <1 gives smaller modules, >1 larger ones")
    parser.add_argument("--seed", type=int, default=42, help="random seed (for repeatable results)")
    parser.add_argument("--trials", type=int, default=10, help="number of Infomap runs; the best is kept")
    parser.add_argument("--out", help="save the hierarchy as JSON to this file")
    args = parser.parse_args()

    df = load_log(args.csv, args.case, args.activity, args.time)
    edges, n_cases = build_dfg(df)
    edges = filter_rare_edges(edges, args.min_share)

    paths, result = run_infomap(edges, args.flow_model, args.markov_time, args.seed, args.trials)
    tree = build_tree(paths)
    score_modules(tree, edges)

    n_activities = df["activity"].nunique()
    print(f"Log: {len(df)} events, {n_cases} cases, {n_activities} activities")
    print(f"DFG: {len(edges)} edges (incl. START/END)")
    print(f"Infomap: {result.num_levels} levels, {result.num_top_modules} top modules, "
          f"codelength {result.codelength:.3f} bits "
          f"(one-level {result.one_level_codelength:.3f})")
    print()
    print_tree(tree)

    if args.out:
        output = {
            "log": args.csv,
            "settings": {k: v for k, v in vars(args).items() if k not in ("csv", "out")},
            "stats": {
                "events": len(df),
                "cases": n_cases,
                "activities": n_activities,
                "levels": result.num_levels,
                "codelength": result.codelength,
                "one_level_codelength": result.one_level_codelength,
            },
            "edges": [{"source": a, "target": b, "count": w} for (a, b), w in edges.items()],
            "hierarchy": tree,
        }
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\nSaved hierarchy to {args.out}")


if __name__ == "__main__":
    main()
