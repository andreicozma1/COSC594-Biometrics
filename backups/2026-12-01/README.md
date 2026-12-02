# COSC 594 Biometrics Backup · December 1, 2026

| Open | Contents |
| --- | --- |
| [Project snapshot](project/) | Code, reports, and local tests |
| [December results](project/results/2026-12-01/) | Three summaries and six scripts |
| [Presentations](presentations/) | Editable PowerPoint and PDF |
| [Recovery evidence](recovery-evidence/) | Verified patch and recovered variants |
| [Embedding provenance](embedding-provenance/) | Five named extraction manifests |

## 1. Restore the project

1. Start from a clean submodule checkout at commit `916c19c`.
2. From the submodule root, run `git apply --check` with the [recovered patch](recovery-evidence/tracked-worktree.patch) as its argument. Apply the patch with `git apply` to restore the tracked edits as unstaged changes.
3. Use the [project snapshot](project/) to restore local files. The [alternate recovery](recovery-evidence/dated-recovery/) also holds test versions and 17 files recovered separately.

## 2. Replay the December studies

The December summaries are ready to read. The saved scripts need setup before execution.

1. Create the Python 3.12 environment using the [locked project setup](project/README.md#3-setup). The scripts expect `.venv/bin/python`.
2. Verify access to Market-1501 and the checkpoints. Re-extract features into the input paths each script expects. The [extraction manifests](embedding-provenance/) and [transfer-run transcript](.codex/transcripts/side-chats/rollout-2026-12-01T13-35-36-01a232e4-0e0a-7af2-b5d4-4d6ab2e92e7c.jsonl) preserve settings and inputs.
3. Reconstruct the study-local `code/` snapshots and run directories before launch. The camera comparison needs the missing `replay-matched.py` helper beside `run.sh`.

The archived Project 3 report cites a camera-shuffle summary that was lost. The [shuffle review transcript](.codex/transcripts/subagents/rollout-2026-12-01T14-10-18-01a23303-d523-7ba1-8cc5-0dcc17f40054.jsonl) preserves reported contrasts and seed checksums.

## 3. Backup inventories

- [Project manifest](MANIFEST.json) records retained files, checksums, symlink targets, and retired snapshots.
- [Private transcript guide](.codex/transcripts/README.md) links to the separate checksum index for 20 transcripts and lists surviving evidence for missing outputs.

## 4. Historical files

- [Initial recovery](recovery-evidence/first-recovery/) preserves the first recovery note and four earlier documents.
- The [archived recovery audit](recovery-evidence/RECOVERY-AUDIT-original.md) preserves the original text and links from the earlier layout.
- The separate September project copy retains its numeric records, run settings, and all 20 figures from `v06`.
