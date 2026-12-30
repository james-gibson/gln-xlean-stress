# gln-xlean-stress

Goal-shared, trust-separated stress test for x-lean against the enormous
`constantterm/gln@2e2c0bfdd88e` proof export documented at
<https://math.mit.edu/~drew/gln/>.

- **Goal packet:** `goal.json` pins the source commit, Lean/Mathlib versions,
  `Challenge.lean` / `comparator.json` hashes, and the solution export hashes.
  Shared read-only with every runner; no runner's verdict is trusted on its own.
- **Overlapping chunks:** `base_prefix + batch_i` (shared base, disjoint
  batches), each a valid prefix-ordered export under `max_lines = 900,000,000`
  (MIT measured con-ron accepting 1,071,000,000 lines and declining at
  1,285,000,000 with `arena: expr constructor at capacity`).
- **Coverage is a union:** counted by declaration hash from the export, never
  summed across overlapping chunks. Both `con-leche` and `con-ron` must cover
  all 2,314,919 declarations.
- **Lossless:** Postgres `FOR UPDATE SKIP LOCKED` claims, per-unit commits,
  CAS spill before commit, lease recovery, and `wasted_work == 0` enforced.
- **Scale:** stable virtual shards (`shard_count = 64`) are independent of node
  count; pass 5 or 10 names in `node_matrix` without moving any module or
  invalidating a commit.

## Run

- `dry_run=true` (default): synthetic fixture on `ubuntu-latest` with a
  per-job `services: db` Postgres container.
- `dry_run=false`: pinned 99.7 GB export on self-hosted runners with shared
  storage (`/mnt/gln-export`) and a shared Postgres DSN in `db_dsn` (GitHub
  Actions service containers are per-job, so a shared DB across jobs must be
  an external service).

The final `verify` job fails unless coverage is complete for both checkers,
no ranges are pending/declined/failed, and `wasted_work == 0`.
