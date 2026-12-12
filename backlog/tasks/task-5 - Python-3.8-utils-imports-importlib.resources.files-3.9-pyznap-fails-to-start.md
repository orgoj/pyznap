---
id: TASK-5
title: >-
  Python 3.8: utils imports importlib.resources.files (3.9+), pyznap fails to
  start
status: Done
assignee:
  - '@pyznap_dev'
created_date: '2026-12-12T15:22:13Z'
updated_date: '2026-12-12T15:23:55Z'
labels:
  - bug
dependencies: []
priority: high
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
gserver2 (Ubuntu, Python 3.8.10) runs 2.3.0 9b35042: every command fails with ImportError at utils.py:25 (importlib.resources.files exists from 3.9), requires-python is >=3.8. Contimex TASK-148, cron stopped. Fix forward: read the sample config via pkgutil.get_data; scan for other 3.9+ constructs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 pyznap.utils imports when importlib.resources has no files (test)
- [x] #2 create_config writes the packaged sample config (test)
- [x] #3 gate passes, agent_review reviewed
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Red test (reload utils without importlib.resources.files) reproduced the ImportError. 2. Fix: pkgutil.get_data in create_config; static scan of pyznap/ for other 3.9+ constructs found none. 3. Version 2.3.1 + CHANGELOG (includes reviewed TASK-3). 4. Gate passed (174 tests). 5. agent_review reviewing tmp/task5-review.diff. 6. Commit, send SHA to Contimex (TASK-148, gserver2); push is the user's.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Review: agent_review_pyznap_558 GO (static, no further findings). Not run on a real 3.8 interpreter; gserver2 verification by Contimex after push.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
pyznap 2.3.1: sample config read via pkgutil.get_data, so pyznap starts on Python 3.8 again (gserver2). Regression test reloads utils without importlib.resources.files. Gate: ruff, 174 unit tests; review GO.
<!-- SECTION:FINAL_SUMMARY:END -->
