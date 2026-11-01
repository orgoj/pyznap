---
id: TASK-2
title: 'Stabilize dev for the vasek3 pilot: pilot fixes, decisions A/B/C, review fixes'
status: Done
assignee:
  - '@pyznap_dev'
created_date: '2026-11-01 08:42'
updated_date: '2026-11-01 08:47'
labels: []
dependencies: []
priority: high
type: bug
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Work done on branch dev on 2026-11-01 (commits 89d5fa5, 15da7da, 6a735ac) to declare a stable version for the pilot on wdt vasek3 (pull backup host, runs dev 2.1.4 d030df8). Pilot facts: /home/michael/work/wdt/ansible-wdt/tmp/wdt_main-pyznap-pilot-problem.md (outside the repo). Scope: (1) send --syslog: --syslog lowered the root log level to INFO which enabled pv progress in -q runs (cron mail); missing syslog socket. (2) inherited send_exclude_property silently skipped a configured dataset. User decisions: A child section without dest inherits parent dests mapped to its path; B clean deletes only valid pyznap names (autosnap only with clean_autosnap=yes), unset type keeps all; C new snapshot names UTC pyznap_YYYY-MM-DD_HH:MM:SSZ_type, old names read as local time, take periods in UTC. Review fixes: prefix-only child dest mapping, dest read errors return 1/2 instead of aborting, exact check_recv match, ssh reuse in take/clean/status, empty-stderr rc 1, ssh close after failed init. Tooling: ruff 0.17.2 in hashed dev lock, gate format->lint->tests/unit. Out of scope: backup-success check (TASK-1), redeploy (user/wdt).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 pyznap -q --syslog send logs INFO to syslog and runs without pv progress; a missing syslog socket is reported once and the run continues (tests)
- [x] #2 send_exclude_property never skips the dataset of the section itself; skipped children are logged at INFO (test)
- [x] #3 A: a child section without dest inherits the parent dests mapped to the child path, incl. root section and grandchildren (tests)
- [x] #4 B: clean never deletes non-pyznap names, autosnap only with clean_autosnap=yes, an unset type keeps all, newest kept (tests)
- [x] #5 C: new names are UTC with Z; old local names are still read; hourly snapshots stay unique across both DST changes, month end and leap day (tests, TZ Europe/Prague and UTC)
- [x] #6 ruff check, ruff format --check and pytest tests/unit pass on dev
- [x] #7 agent_review reviewed the change set and its findings are fixed or rejected with reasons
- [x] #8 version bumped and CHANGELOG released, ready for the vasek3 pilot
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Implemented and tested on dev (89d5fa5, 15da7da, 6a735ac). 2. agent_review reviews the change set 3b0db64..HEAD (plan review before work was not possible: work predates the task). 3. Fix accepted findings with tests, gate. 4. Bump version to 2.3.0 (CHANGELOG Unreleased -> 2.3.0), Done. 5. Hand over to the user for the vasek3 pilot (deploy is the user's / wdt_main's).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Review 1 (agent_review_pyznap_558): HIGH clean relied on the listing order; old local and new UTC names do not sort by time (Prague midnight). Fixed: keep/delete by the epoch parsed from the name, ties keep listing order; test with 3 listing orders in Europe/Prague and UTC (fails on the old code).

Review 2: PASS (agent_review_pyznap_558, static review of all focus areas, no further findings). Month end / leap day take tests now also run in Europe/Prague and UTC. Version 2.3.0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Stable 2.3.0 on dev for the vasek3 pilot: --syslog no longer enables pv progress in -q runs, missing syslog socket reported once; send_exclude_property never skips the section dataset; decisions A (child dest inheritance), B (clean only valid pyznap names, clean_autosnap, unset type keeps all, newest by name time), C (UTC names with Z, old local names read, UTC periods); review fixes; ruff 0.17.2 gate. Verified: ruff check/format --check, 154 unit tests (TZ Europe/Prague and UTC, DST, month end, leap day), agent_review PASS. Deploy to vasek3 is the user's.
<!-- SECTION:FINAL_SUMMARY:END -->
