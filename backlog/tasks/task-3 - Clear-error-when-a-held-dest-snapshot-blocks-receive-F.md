---
id: TASK-3
title: Clear error when a held dest snapshot blocks receive -F
status: Done
assignee:
  - '@pyznap_dev'
created_date: '2026-11-02 09:03'
updated_date: '2026-11-02 09:10'
labels: []
dependencies: []
priority: high
type: bug
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Pull target, pyznap 2.3.0: dest's newest snapshot X carried a user hold; source rotated X away, newest common became older B. Incremental B->newest with receive -F must destroy dest snapshots newer than B, fails with EBUSY ('cannot receive incremental stream: dataset is busy'), retried every run; backup stopped ~14 h with no hint. Requested by contimex_main (hcom #275414). Tests on mocks only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Before an incremental receive -F (send_filesystem and send_filesystem_stepwise), held dest snapshots newer than the base are detected and no transfer starts
- [x] #2 One error names the dest dataset, each held snapshot, its hold tags and the base, and says to release the hold or move it to the base; the dataset returns 1 (no retry)
- [x] #3 pyznap never releases a hold (no zfs release call anywhere in the send path)
- [x] #4 The detection queries the parsable form (zfs list -H -p -o name,createtxg,userrefs; zfs holds -H) and runs only when dest has snapshots that are not common with source
- [x] #5 A failing hold query logs a warning and does not block the transfer
- [x] #6 A receive failing with 'dataset is busy' gets its own hint (another zfs receive, open files on the mount)
- [x] #7 Unit tests with a mocked command runner cover: held newer snapshot blocks, held older snapshot does not, no holds proceeds, query failure proceeds, EBUSY hint, stepwise path
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
See tmp plan reviewed by agent_review: new read-only queries (zfs list -H -p -o name,createtxg,userrefs; zfs holds -H) in pyzfs; helper in send.py checks held dest snapshots newer than base before incremental -F send (send_filesystem, stepwise) when dest has non-common snapshots; rc 1 with one clear error; query failure = warning, proceed; EBUSY hint in send_snap; tests in tests/unit/test_held_snapshots.py.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added read-only zfs.snapshot_userrefs (zfs list -H -p -o name,createtxg,userrefs) and zfs.snapshot_hold_tags (zfs holds -H); send._held_newer_than_base checks before incremental receive -F in send_filesystem and send_filesystem_stepwise when dest has non-common snapshots, logs one error (dataset, held snapshots, tags, base, release/move hint) and returns 1; query failure warns and proceeds; holds released between queries do not block; send_snap adds a busy hint on 'dataset is busy' (rc 2 kept). No release call. Verified: ruff clean, 172 unit tests (18 new in tests/unit/test_held_snapshots.py); plan and result reviewed by agent_review (P1 race fixed in b615cfc).
<!-- SECTION:FINAL_SUMMARY:END -->
