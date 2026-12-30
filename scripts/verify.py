#!/usr/bin/env python3
"""Final gate: complete coverage under both checkers and zero wasted work."""

import argparse
import json
import os
import pathlib
import sys

XLEAN = pathlib.Path(os.environ.get("XLEAN_HOME", "../lemon-x-files")).resolve() / "packages" / "x-lean"
sys.path.insert(0, str(XLEAN))
import coordinator  # noqa: E402
import db  # noqa: E402
import mirror_store  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--goal", default="goal.json")
    p.add_argument("--db", required=True)
    p.add_argument("--plan-id", required=True)
    args = p.parse_args()
    goal = json.loads(pathlib.Path(args.goal).read_text())
    want = goal["solution_export"]["declarations"]
    con = db.connect(args.db)
    try:
        rep = coordinator.report(con, args.plan_id)
        leche = mirror_store.coverage_union(con, checker="con-leche")
        ron = mirror_store.coverage_union(con, checker="con-ron")
        ok = (rep["pending"] == 0 and rep["running"] == 0
              and rep["declined"] == 0 and rep["failed"] == 0
              and rep["wasted_work"] == 0
              and leche >= want and ron >= want)
        print(json.dumps({"report": rep, "con_leche_covered": leche,
                          "con_ron_covered": ron, "expected": want,
                          "pass": ok}, indent=2))
        return 0 if ok else 1
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
