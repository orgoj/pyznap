---
id: TASK-1
title: Backup-success check on the receiving host
status: Done
assignee: []
created_date: '2026-11-01 08:37'
updated_date: '2026-11-01 09:24'
labels:
  - 'resolution:obsolete'
dependencies: []
references:
  - tmp/phase2-backup-check-proposal.md
type: feature
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Daily check on the backup target (e.g. pull host vasek3) that reports dest datasets which stopped receiving: stale newest pyznap snapshot, stuck receive_resume_token, never received, missing dest root; no ssh to sources, cron with --syslog, Nagios-style exit codes. Proposal with two variants (pyznap check-backups recommended vs zfs-report): tmp/phase2-backup-check-proposal.md (local, not in git). Waits for the user's choice and approval; needs analysis/specification before implementation.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
# Phase 2 proposal: backup-success check on the receiving host

Goal: a quick daily check that runs on the target (e.g. vasek3, pull over ssh) and reports
which backup datasets stopped receiving (stale, stuck resume state, never received). It
needs no ssh to the sources, works from cron with `--syslog`, and gives an exit code a
monitor can use.

## What it checks (both variants)

For each `dest` in the pyznap config that is local on this host (incl. dests that child
sections inherit, decision A), list the local dest tree in one parsable call:
`zfs list -H -p -r -t snapshot -o name,creation <dest>` plus
`zfs get -H -p -r -o name,value receive_resume_token <dest>`.
For every dataset in that tree:

- newest pyznap snapshot (by `creation`) older than `check_max_age` (default 26h,
  per-section option) -> ERROR "stale since <time>"
- `receive_resume_token` set and older than one run -> WARNING "interrupted receive"
- dest root exists, but no pyznap snapshot at all -> ERROR "never received"
- dest root missing -> ERROR

Output: one line per problem on stderr (cron mail only on problems), a summary at INFO
(syslog), exit 0 OK / 1 WARNING / 2 ERROR (Nagios style). Optional `--json`.
Out of scope: a source child that was never sent at all (needs a source listing over ssh;
that is the existing `pyznap verify`, which stays as the deep check).

## Variant 1 (recommended): `pyznap check-backups` in pyznap

- Reads the same config with the same semantics (dest mapping, inheritance, `exclude`,
  `send_exclude_property`): no second implementation that can drift.
- Reuses what dev already has: `verification.py` (`Status`, report and Nagios output),
  `findprops`, logging/syslog setup, the unprivileged test style (fakes, frozen clock).
- Deploy: same Ansible role and venv as pyznap, one extra cron line.
- Effort: about 1-2 days including tests (stale/fresh/resume/missing, DST and frozen clock,
  pull config with ssh sources and local dests).

## Variant 2: zfs-report on the target

- Today `--verify-pyznap` checks retention counts of datasets that pyznap snapshots
  locally. It does not know dest mappings, pull configs (`ssh:...` sections), or
  inheritance (A). All of that would have to be rewritten in Rust.
- State: unfinished and not tried out yet (user). Blocked by its own gate: anyhow lock fix
  (RUSTSEC), pre-commit hook without `--locked`, 15 failing integration tests.
- Strength: fast single binary, already a report tool with exit codes. It parses ages from
  `creation` and types from the name suffix, so new UTC names (`..._HH:MM:SSZ_<type>`) need
  no change there.
- Effort: gate fixes about 1 day, then dest mapping + pull config + inheritance about 3-5
  days, plus keeping two config parsers in sync for good.

## Recommendation

Variant 1. The check depends on pyznap's config semantics, which just changed (A, B, C),
and one implementation is the only way to keep it correct. zfs-report stays the
retention/inventory report. If the user wants it there later, it can call
`pyznap check-backups --json` instead of parsing pyznap configs itself.

## What zfs-report needs after phase 1 (independent of this choice)

- Decision B: an unset retention type means "keep all": no expected count, not 0
  (zfs-report already skips 0 counts; check that "unset" does not inherit a count wrongly).
- `clean_autosnap`: new option; `autosnap_*` names are no longer pyznap-managed by default.
- Decision C: new names `pyznap_YYYY-MM-DD_HH:MM:SSZ_<type>` (UTC); older names without `Z`
  are local time. zfs-report uses `creation` for ages, so only name display/matching is
  affected; matching by `contains("_<type>")` should become a suffix match.
- Decision A: a child section without `dest` now inherits the parent's dests.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Not done in pyznap. User decision: the backup-success check on the receiving host goes to zfs-report (Rust), an independent mechanism that verifies what pyznap does, never the same code. Proposal (variant 2 = zfs-report) handed to the zfs-report instance; tracked as a zfs-report task there.
<!-- SECTION:FINAL_SUMMARY:END -->
