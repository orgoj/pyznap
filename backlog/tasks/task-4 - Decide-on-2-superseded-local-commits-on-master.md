---
id: TASK-4
title: Decide on 2 superseded local commits on master
status: To Do
assignee: []
created_date: '2026-11-22T18:06:00Z'
labels: []
dependencies: []
priority: low
type: chore
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Local branch master holds 2 commits not on origin/master: 2d025b4 (Add vetted dev lock and unprivileged test suite as default pytest run) and 61ace6b (Fix review bugs in send, clean, config and ssh handling). Both are superseded by the dev work (89d5fa5); production line is dev. Dropping them means resetting local master to origin/master (discards unpushed commits): user decision only, never done by an agent on its own. Moved from the agent bundle TODO.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 User decided whether to drop or keep 2d025b4 and 61ace6b
- [ ] #2 Local master matches the decision (git log origin/master..master shows the expected commits)
<!-- AC:END -->
