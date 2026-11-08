# Knowledge store integrity receipt (2026-11-08, after the stash incident and restoration)

Produced read-only by `scripts/ks_receipt.py --base 0bda87a0` (raw bytes, no line-ending normalisation, no writes under the
store) and `scripts/ks_primary_manifest.py`. Raw output: `docs/baselines/2026-11-08-integration/ks_receipt.json|.txt`,
`primary_manifest.txt`. Both exited 0. HEAD at the time: 10d987aa.

## Results
| Check | Result |
|---|---|
| ledger/ledger.jsonl SHA-256 | 308e5dae9374f4574de718fc0e1dc44e9295dc197c08723008a244c230873adc (18,201,663 B, 0 CRLF) |
| ledger lines / puts / commits | 16,622 / 16,590 / 32 |
| hash chain | ok; head 01ece7aea1b1fdc57fe877df8cedc6fad84b0fa471233ea7d2c952d101bb7277 |
| blobs referenced / on disk | 11,751 / 11,751; 0 missing, 0 hash mismatch, 0 size mismatch |
| view c0016535 / c0016609 / c0016622 | 11,033 / 11,095 / 11,096 listed files, every one hash-verified, 0 bad |
| Git LFS | 8 objects; file SHA-256 == pointer oid and size == pointer size for all 8 |
| committed changes under data/knowledge_store since 0bda87a0 | none |
| canonical primary manifest | b89534046bcf...d505ed reproduced from the files on disk; 129/129 bodies match their listed hashes |

## The 11,098 vs 11,096 count
Each view directory holds its listed content files plus exactly two control files written by the store when it builds a
view: `.view.json` (the file -> blob-hash map, itself the source of the 11,096 count) and `.complete` (the commit id,
written last to mark the build finished). The receipt lists every file present but not in `.view.json`; for all three
views the only such files are these two. They are not corruption and not content.

## views/current
Git records `views/current` as a symlink (mode 120000, target text `c0016622`). This Windows account has no symlink
privilege, so the working tree uses an NTFS directory junction to `views/c0016622` instead. It resolves to the same files,
but Git reports the path as deleted (` D`). Never `git stash`, `git checkout --` or reset that path on Windows: Git would
replace the junction with a text file and, during the 2026-11-07 incident, deleting the junction removed the target's files.
Those were restored byte-exact from Git objects (`scripts/ks_restore_from_git.py`) and are verified above.

## Runtime-store changes (not corpus)
`integrity.json` and `integrity.log` are rewritten/appended by `python -m operator_ai.knowledge_store verify` and show as
modified. `STATE.json`, `store.log`, `cron.log`, `mirror_log.jsonl` and `index.sqlite` are runtime files the running server
may touch. None is a teaching body, blob, ledger line or view file. They are left uncommitted.

## Mirror and replica
The Linux mirror and replica paths configured in `knowledge_store.py` do not exist on this machine, so
`knowledge_store verify` reports "no mirror HEAD.json" and "no replica yet". That is an absent backup copy, not corruption
of the primary; verifying the mirror and the restore drill needs the production host (independent verification).

## Aggregate manifest hash
Earlier attempts used `path<TAB>sha` with filesystem paths and failed. The specification's labels are `C/<file>` for the
100 transcripts and `S/<file>` for the 29 SOPs, in the order the specification lists them, TAB, raw-byte SHA-256, LF after
every line. With that layout the hash is reproduced exactly from disk. No original file was changed to force a match.
