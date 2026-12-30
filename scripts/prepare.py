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
import mirror_store  # noqa: E402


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
    p.add_argument("--synthetic", action="store_true",
                   help="dev-only: generate a small fixture instead of the upstream export")
    p.add_argument("--no-layers", action="store_true",
                   help="use fixed line slicing instead of cumulative layer prefixes")
    p.add_argument("--names", help="optional names-Results.txt for exact target-layer detection")
    args = p.parse_args()

    goal = json.loads(pathlib.Path(args.goal).read_text())
    goal_sha = args.goal_sha or sha256_file(args.goal)
    work = pathlib.Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    boundaries = layer_names = layer_index = None
    if args.synthetic:
        raw = work / "Results-solution.ndjson"
        if not raw.is_file():
            with open(raw, "w", encoding="utf-8") as fh:
                for i in range(120):
                    fh.write(json.dumps({"name": "D%03d" % i}) + "\n")
        goal["solution_export"]["uncompressed_sha256"] = sha256_file(raw)
        cfg = dict(goal["checkers"], max_lines=40, base_lines=10, batch_lines=30)
    else:
        # Default: real pinned upstream export, both sha256s verified, sliced by layer.
        raw = ensure_export(goal, work)
        cfg = goal["checkers"]
        if not args.no_layers:
            targets = (set(pathlib.Path(args.names).read_text().split())
                       if args.names else None)
            layer_index = chunker.index_layers(raw, target_names=targets)
            unique = []
            for layer in layer_index["layers"]:
                if not unique or layer["end_line"] != unique[-1]["end_line"]:
                    unique.append(layer)
            boundaries = [l["end_line"] for l in unique]
            layer_names = [l["layer"] for l in unique]
            (work / "layers.json").write_text(json.dumps(layer_index, indent=2) + "\n")
    man = chunker.build_chunks(
        raw, work / "chunks",
        max_lines=args.max_lines or cfg["max_lines"],
        base_lines=args.base_lines or cfg["base_lines"],
        batch_lines=args.batch_lines or cfg["batch_lines"],
        checker="con-ron", toolchain=cfg["toolchain"],
        boundaries=boundaries, layer_names=layer_names,
    )
    chunker.verify_chunks(man)
    chunker.write_manifest(man, work / "chunks.json")
    (work / "chunk_units.json").write_text(json.dumps(chunker.chunk_units(man), indent=2))
    by_chunk = {c["batch_frame"]: c["chunk_id"] for c in man["chunks"] if c.get("batch_frame")}
    if boundaries is not None:
        by_chunk["base"] = "chunk_base"
    index_rows = []
    for e in man["frames"]["entries"]:
        index_rows.append(dict(e, chunk_id=by_chunk.get(e["key"]),
                               size=e.get("compressed_size"), path=man["frames"]["path"]))
    con = db.connect(args.db)
    try:
        mirror_store.record_cache_index(con, goal_sha, index_rows)
        try:
            out = coordinator.make_plan(con, args.plan_id, goal_sha,
                                        goal["xlean"]["shard_count"],
                                        args.nodes.split(","), chunker.chunk_units(man))
        except coordinator.Refused as exc:
            if exc.code != "PLAN_EXISTS":
                raise
            # Idempotent prep: the plan is already registered; report its state.
            out = coordinator.report(con, args.plan_id)
        indexed = mirror_store.cache_index_entries(con, goal_sha)
    finally:
        con.close()
    report = {
        "goal_sha": goal_sha, "upstream": not args.synthetic,
        "layers": layer_index,
        "chunks": [{
            "chunk_id": c["chunk_id"], "layer": c.get("layer"),
            "lines": c["lines"], "line_end": c["line_end"],
            "sha256": c["sha256"], "declarations": len(c["declarations"]),
            "base_frame": c["base_frame"], "batch_frame": c["batch_frame"],
        } for c in man["chunks"]],
        "frames": {"path": man["frames"]["path"],
                   "sha256": man["frames"]["sha256"],
                   "size": man["frames"]["size"],
                   "entries": man["frames"]["entries"]},
        "cache_index_rows": len(indexed),
        "plan": out,
    }
    (work / "prep-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
