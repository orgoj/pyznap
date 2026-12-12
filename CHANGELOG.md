# Changelog
All notable changes to pyznap will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

## [2.3.2] - 2026-12-12
### Fixed
- send: a dest whose `exclude` rules match every dataset of the section is skipped without opening it
  (e.g. `[tank/backup]` with only its own retention inherits the dest of `[tank]` with `exclude = */backup*`;
  the missing or forbidden dest failed every run). Descendants that do not match are still sent.
- send: a blank `exclude` slot for one dest (`exclude = */log, `) crashed the send to that dest.

## [2.3.1] - 2026-12-12
### Fixed
- Python 3.8: pyznap failed to start (ImportError, `importlib.resources.files` is 3.9+); the sample config is
  read with `pkgutil.get_data`.
- send: a held dest snapshot newer than the base no longer fails every run with a bare "dataset is busy";
  the transfer is skipped with one error naming the held snapshots, their tags and the base. Holds are
  never released. Other "dataset is busy" receive errors get a hint (another receive, open files).

## [2.3.0] - 2026-11-01
### Changed
- New snapshot names are UTC: `pyznap_YYYY-MM-DD_HH:MM:SSZ_<type>` (unique across DST changes); old names
  without `Z` are read as local time. take periods (day, week, month, year) are UTC.
- `clean` deletes only snapshots with a valid pyznap name; sanoid `autosnap_*` only with `clean_autosnap = yes`.
- A snapshot type without a configured count keeps all its snapshots (it was deleting all of them).
- A child section without `dest` inherits the parent's dests (mapped to the child path); it was never sent.
- `send_exclude_property` no longer skips the dataset of the section itself; skips are logged at INFO.
### Fixed
- `--syslog` lowered the level used for pv progress, so `-q --syslog send` mailed pv progress from cron.
- clean keeps the newest snapshots by the time in the name, not by the listing order (old local and new UTC names).
- Missing syslog socket is reported once instead of a traceback per message.
- send: child dest names replaced every occurrence of the source name, not only the prefix.
- send: errors while reading an existing dest aborted the whole run.
- check_recv matched other datasets ending with the same name.
- take/clean/status opened a second ssh connection per section.
- rc 1 with empty stderr raised IndexError; ssh close after a missing key raised AttributeError.


## [2.2.0] - 2026-04-04
### Fixed
- Fix config mutation: `.pop(0)` calls no longer destroy the original config, enabling `full` command reuse (Fix 1.1)
- Fix `validate-config` CLI command crash with `UnboundLocalError` (Fix 1.2)
- Fix `status` command using wrong SSH key for remote destinations (Fix 1.3)
- Fix `verify` command using first dest key for all destinations (Fix 1.4)
- Add `pipefail` to shell pipelines to detect intermediate failures in `zfs send | mbuffer | pv` chains (Fix 1.5)
- Add debug logging when `zfs receive -F` (force) is used (Fix 1.6)
- Restore `resume` config flag handling — error with instructions when `resume=no` but token exists (Fix 2.1)
- Stepwise send now returns exit code 2 for transient errors (SSH timeout, connection refused) enabling retry (Fix 2.2)
- Batch `getprops()` calls in verification for better performance (Fix 2.3)
- Mark dead code helpers in `send_helpers.py`/`status_helpers.py` as target architecture (Fix 2.4)
- Fix `take_snap()` computing snapshot name multiple times (Fix 3.1)
- Add error handling for malformed snapshot names in `fix.py` (Fix 3.2)
- Deduplicate snapshot categorization logic using `SnapshotCategorizer` (Fix 3.3)


## [1.6.0] - 2020-09-22
### Added
- Added resumable send/receive.
Use the `resume` option in the config file or the `-r` flag for `pyznap send`.
- Added options `dest_auto_create`, `retries` and `retry_interval`.


## [1.5.0] - 2020-03-15
### Added
- Added zfs raw send for encrypted or compressed datasets.
Use the `raw_send` option in the config file or the `-w` flag for `pyznap send`.


## [1.4.3] - 2019-09-07
### Fixed
- pyznap would falsely assume executables such as 'pv' exist on SmartOS even when not present.


## [1.4.2] - 2019-08-30
### Fixed
- Catch DatasetNotFoundError if dataset was destroyed after starting pyznap.


## [1.4.1] - 2019-08-27
### Fixed
- Close stderr to detect broken pipe.
- Raise CalledProcessError if there is any error during zfs receive.


## [1.4.0] - 2019-08-27
### Added
- You can now exclude datasets when sending using [Unix shell-type wildcards](https://docs.python.org/3/library/fnmatch.html).
Use the `exclude` keyword in the config or the `-e` flag for `pyznap send`.


## [1.3.0] - 2019-08-22
### Added
- pyznap can now pull data over ssh, i.e. you can now send form local to local, local to remote,
remote to local and remote to remote. Note that remote to remote is not direct, but via the local
machine.
- `pv` now outputs status once per minute when stdout is redirected (e.g. to a file).

### Changed
- Rewrote local/remote 'zfs send' commands in a more uniform manner.

### Fixed
- Enforce python>=3.5 in setup.py.


## [1.2.1] - 2019-07-15
### Fixed
- Removed `configparser` dependency.


## [1.2.0] - 2019-07-14
### Added
- pyznap now uses compression for sending over ssh. Current supported methods are `none`, `lzop`
(default), `lz4`, `gzip`, `pigz`, `bzip2` and `xz`. There is a new config option (e.g. `compress = none`)
and a new flag `-c` for `pyznap send`.
- `mbuffer` is now also used on the dest when sending over ssh.

### Changed
- Rewrote how commands are executed over ssh: Implemented own SSH class, removed paramiko dependency.
- General code cleanup.


## [1.1.3] - 2019-07-14
### Fixed
- Send would fail on FreeBSD due to missing stream_size.


## [1.1.2] - 2018-11-27
### Added
- Catch KeyboardInterrupt exceptions.

### Changed
- Code cleanup.


## [1.1.1] - 2018-11-17
### Changed
- Changed frequency of 'frequent' snapshots to 1 minute. Interval at which 'frequent' snapshots
are taken can be controlled by cronjob. This allows users to take snapshots at different intervals
(1min, 5min, 15min, ...).
- Code cleanup in process.py. No more overwriting of subprocess functions.

### Fixed
- Fixed pv width to 100 chars.


## [1.1.0] - 2018-10-15
### Added
- pyznap now uses `pv` to show progress of zfs send operations.
- Better error handling during zfs send over ssh.

### Fixed
- Changed readme to only mention python 3.5+.


## [1.0.2] - 2018-08-15
### Added
- More verbose error messages when CalledProcessError is raised.

### Fixed
- Send over ssh would fail with OSError if dataset has no space left.


## [1.0.1] - 2018-08-13
### Added
- pyznap now checks if the dest filesystem has a 'zfs receive' ongoing before trying to send.
- Added more helpful error message when source/dest do not exist.
- Added a changelog.

### Fixed
- Fixed bug where ssh connection would be opened but not closed if dataset does not exist.


## [1.0.0] - 2018-08-10
### Added
- Added tests to test pyznap running over time.

### Changed
- Code cleanup.
- Changed some docstrings.
- Extended Readme.

### Fixed
- Fixed multiline ZFS errors not being matched.


## [0.9.1] - 2018-08-08
### Fixed 
- Logging was writing to stderr instead of stdout.


## [0.9.0] - 2018-08-07
### Added
- First release on PyPI.
