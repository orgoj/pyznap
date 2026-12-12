---
id: TASK-6
title: send opens a dest the exclude rules skip entirely; blank exclude slot crashes
status: Done
assignee:
  - '@pyznap_dev'
created_date: '2026-12-12T15:54:45Z'
updated_date: '2026-12-12T16:02:30Z'
labels:
  - bug
dependencies: []
priority: high
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
gserver2 (Contimex TASK-148): [tank/backup] (snap=no, clean=yes, no dest) under [tank] with exclude '*/backup*' inherited the dest (decision A) and send failed every run opening data/gsdata2/backup (rc=1); no config way to opt out. 1.6 did not send it. Fix: send_config does not access a dest (no ssh, no zfs get) when its exclude rules match every dataset of the section; unmatched descendants are still sent; inheritance unchanged. A blank exclude slot crashed send.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 a fully excluded send never opens the dest, unmatched descendants are still sent (tests, gserver2 config)
- [x] #2 a skipped dest consumes its per-dest options; a blank exclude slot sends everything to that dest (tests)
- [x] #3 gate passes, agent_review reviewed
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Review 1 NO-GO (agent_review_pyznap_558): filtering inherited dests in read_config loses unmatched descendants and misaligns per-dest options. Approach 2: inheritance unchanged; send_config computes the datasets left after the exclude rules per dest and skips the dest (after its per-dest pops) when none are left; blank exclude slot (None) normalized to []. Tests tests/unit/test_inherited_dest_exclude.py (3 red on old code). Gate 178 passed. Next: review 2, commit 2.3.2, SHA to Contimex.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Review 1 NO-GO (read_config filtering lost unmatched descendants, misaligned options, blank-slot crash); reworked to send-time filtering. Review 2 GO (agent_review_pyznap_558, static). No live ZFS/ssh verification; gserver2 check by Contimex.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
pyznap 2.3.2: send skips a dest without opening it when its exclude rules match every dataset of the section (gserver2 tank/backup), unmatched descendants still sent; blank exclude slot no longer crashes. 4 regression tests, gate 178 passed, review GO.
<!-- SECTION:FINAL_SUMMARY:END -->
