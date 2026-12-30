#!/usr/bin/env python3
"""Verify the goal packet, unpack the pinned export, build overlapping chunks,
and register the plan in the DB service. Streams: no whole-file loads."""

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import urllib.request

XLEAN = pathlib.Path(os.environ.get("XLEAN_HOME", "../lemon-x-files")).resolve() / "packages" / "x-lean"
sys.path.insert(0, str(XLEAN))
import chunker  # noqa: E402
import coordinator  # noqa: E402
import db  # noqa: E402


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ensure_export(goal, work):
    exp = goal["solution_export"]
    zst = work / "Results-solution.ndjson.zst"
    raw = work / "Results-solution.ndjson"
    if not raw.is_file():
        if not zst.is_file():
            print("downloading %s" % exp["url"], file=sys.stderr)
            with urllib.request.urlopen(exp["url"], timeout=1200) as resp, open(zst, "wb") as out:
                while True:
                    buf = resp.read(1 << 20)
                    if not buf:
                        break
                    out.write(buf)
        got = sha256_file(zst)
        if got != exp["compressed_sha256"]:
            raise SystemExit("compressed export hash mismatch: %s" % got)
        subprocess.run(["zstd", "-d", "-f", str(zst), "-o", str(raw)], check=True)
    got = sha256_file(raw)
    if got != exp["uncompressed_sha256"]:
        raise SystemExit("uncompressed export hash mismatch: %s" % got)
    return raw


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--goal", default="goal.json")
    p.add_argument("--db", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--plan-id", required=True)
    p.add_argument("--nodes", required=True)
    p.add_argument("--max-lines", type=int)
    p.add_argument("--base-lines", type=int)
    p.add_argument("--batch-lines", type=int)
    p.add_argument("--goal-sha", default=None)
    args = p.parse_args()

    goal = json.loads(pathlib.Path(args.goal).read_text())
    goal_sha = args.goal_sha or sha256_file(args.goal)
    work = pathlib.Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    raw = ensure_export(goal, work)
    cfg = goal["checkers"]
    man = chunker.build_chunks(
        raw, work / "chunks",
        max_lines=args.max_lines or cfg["max_lines"],
        base_lines=args.base_lines or cfg["base_lines"],
        batch_lines=args.batch_lines or cfg["batch_lines"],
        checker="con-ron", toolchain=cfg["toolchain"],
    )
    chunker.verify_chunks(man)
    chunker.write_manifest(man, work / "chunks.json")
    (work / "chunk_units.json").write_text(json.dumps(chunker.chunk_units(man), indent=2))
    con = db.connect(args.db)
    try:
        out = coordinator.make_plan(con, args.plan_id, goal_sha,
                                    goal["xlean"]["shard_count"],
                                    args.nodes.split(","), chunker.chunk_units(man))
    finally:
        con.close()
    print(json.dumps({"goal_sha": goal_sha, "chunks": len(man["chunks"]),
                      "lines_per_chunk": [c["lines"] for c in man["chunks"]],
                      "plan": out}, indent=2))


if __name__ == "__main__":
    main()
