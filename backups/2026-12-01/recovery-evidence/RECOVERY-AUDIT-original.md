# COSC 594 project recovery

## 1. What is verified

- All 94 files tracked at submodule commit `916c19c` are present.
- The recovered **entire tracked diff** matches the SHA-256 recorded before deletion on December 1 at 2:00:50 p.m. EST. It covers 13 paths, including nine source modules. See [tracked changes](recovery-evidence/tracked-worktree.patch) and [verification](recovery-evidence/verification.json).
- The [Project 3 report](docs/project-3.md), [experiment log](docs/experiment-log.md), ignored local tests, figures, configuration files, and scripts were recovered from Git, transcript patches, complete readbacks, or surviving copies.
- The three December studies each have their original summary JSON and two replay or analysis scripts. The summaries each report 3,368 queries.
  - [Plain OSNet transfer](results/2026-12-01/osnet-transfer-gap)
  - [AIN transfer](results/2026-12-01/osnet-ain-transfer-gap)
  - [MSMT17 OSNet camera comparison](results/2026-12-01/osnet-camera-transfer)
- The historical `COSC594-Biometrics-Project copy` contains matching embedding bytes for plain Market, plain MSMT17, plain three-source, MSMT17 AIN, and three-source AIN. The [embedding inventory](recovery-evidence/embedding-copies.json) gives the paths and hashes. The recovered scripts still expect their original directory layout and associated metadata.
- All 60 recovered Python files passed syntax parsing. The three December shell scripts passed `bash -n`. Runtime tests and experiment replays were outside this recovery pass.

## 2. What Git kept

The parent index points at submodule commit `72362b3`. The submodule’s own Git database survives in the parent at `.git/modules/COSC594-Biometrics-Project`. Its local `HEAD`, stored `origin/main`, and saved index point to `916c19c`. The index has zero staged changes. Local history and reflogs preserve older commits. The unreachable objects inspected did not produce a newer checkout.

The parent Git database also holds three project ZIP blobs. Their archive directories were inspected directly from Git. The latest adds the October 23 assignment brief to an otherwise September-era snapshot.

| Archive | Git blob | Latest relevant contents |
| --- | --- | --- |
| `COSC594-Biometrics-Project.zip` | `a118b3b7ae28824728a85521754136010b84a781` | September 9 |
| `COSC594-Biometrics-Project 2.zip` | `f05d88fcc47a9cc14db1e1a1e718a394d7093468` | September 12 |
| `COSC594-Biometrics-Project 3.zip` | `e8c07aa3ab93abf3f4cda5982b3698d1ff103f3d` | October 23 |

The 258 temporary Git pack files repeat the three archive payload sizes. Their recent timestamps do not establish a recent backup. Preserve the parent Git database and avoid garbage collection while these archives are still useful.

## 3. What the transcripts kept

The local active and archived session logs were searched from October 29 at 9:14:22 a.m. EDT, the stored commit time of `916c19c`, through the first confirmed missing-path check on December 1 at 6:14:28 p.m. EST. This includes earlier sessions resumed during that window. Repeated records were deduplicated and operations were scoped to this project. A live remote lookup was outside this pass.

| Evidence | Count |
| --- | ---: |
| Session logs with scoped project records | 37 |
| Completed patch events | 194 |
| File-level patch operations | 246 |
| Distinct patched paths | 74 |
| Successful commands flagged as possible writes | 180 |
| Failed commands flagged as possible writes | 26 |

- [Exact patch records](recovery-evidence/patches.jsonl) preserve the edit and its source log and line.
- [Shell write locators](recovery-evidence/shell-write-locators.jsonl) identify candidate write commands for follow-up. Counts include generated outputs and commands that may have had no persistent effect.
- [Replay inventory](recovery-evidence/replay-inventory.jsonl), [expanded replay inventory](recovery-evidence/expanded-replay-inventory.jsonl), and [full-file readbacks](recovery-evidence/manual-read-captures.json) record what applied and which contexts were missing. A later complete readback can recover a path even when an earlier patch could not be replayed.
- The transcript shows that a source snapshot and patch were written within the deleted transfer-study folder. The tracked diff checksum and source reads provide independent recovery evidence.
- VS Code Local History contained September README versions. No matching VS Code hot-exit backup or open deleted file was found in the scoped checks.

## 4. What still has gaps

- The exact tracked diff covers the recorded snapshot. Git does not cover ignored or untracked files in that checksum.
- Untracked and ignored files have mixed provenance. Some earlier diagnostics and generated payloads are only partially represented in the retained logs.
- Complete December evaluation directories, including per-query records and ranked lists, were not recovered. The summary JSON preserves the reported scores and intervals. Some original inputs survive separately.
- This is a separate working copy without its own `.git`. The deleted path, both earlier recovery folders, and the surviving Git database and index were preserved.
