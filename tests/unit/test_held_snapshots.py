"""TASK-3: a held dest snapshot newer than the base blocks 'zfs receive -F'.

Unprivileged: zfs commands answer from a fake check_output (parsable -H -p output), sends are spied.
"""

import io
import logging
from subprocess import CalledProcessError
from unittest.mock import Mock

import pytest

import pyznap.pyzfs as zfs
from pyznap import send

DEST = 'backup/tank'
A = 'pyznap_2026-11-01_10:00:00Z_hourly'
B = 'pyznap_2026-11-01_11:00:00Z_hourly'
X = 'pyznap_2026-11-01_11:15:00Z_frequent'
C = 'pyznap_2026-11-02_01:00:00Z_hourly'
OLD = 'pyznap_2026-10-01_00:00:00Z_daily'


class FakeSnap:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return self.name

    def stream_size(self, *args, **kwargs):
        return 0


class FakeFs:
    def __init__(self, name, snapnames):
        self.name = name
        self._snaps = [FakeSnap(f'{name}@{s}') for s in snapnames]

    def snapshots(self):
        return list(self._snaps)

    def getprops(self):
        return {}


class FakeZfs:
    """Answers zfs list/holds from (snapname, createtxg, userrefs) rows and logs every command."""

    def __init__(self, rows, holds=None, fail=None):
        self.rows, self.holds, self.fail, self.calls = rows, holds or {}, fail, []

    def __call__(self, cmd, ssh=None, **kwargs):
        self.calls.append(cmd)
        if self.fail and cmd[1] == self.fail:
            raise CalledProcessError(1, cmd, stderr='cannot open: permission denied\n')
        if cmd[:2] == ['zfs', 'list']:
            return [[f'{DEST}@{n}', str(txg), str(refs)] for n, txg, refs in self.rows]
        if cmd[:2] == ['zfs', 'holds']:
            return [[name, tag, 'Sun Nov  1 11:20 2026'] for name in cmd[3:] for tag in self.holds.get(name, [])]
        raise AssertionError(f'unexpected command {cmd}')


@pytest.fixture
def setup(monkeypatch):
    def make(source_names, dest_rows, holds=None, fail=None):
        fake = FakeZfs(dest_rows, holds, fail)
        sent = []
        monkeypatch.setattr(zfs, 'check_output', fake)
        monkeypatch.setattr(send, 'check_recv', lambda name, ssh=None: False)
        monkeypatch.setattr(send.zfs, 'open', lambda name, ssh=None: FakeFs(DEST, [r[0] for r in dest_rows]))
        monkeypatch.setattr(
            send, 'send_snap', lambda snap, dest, base=None, **kw: sent.append((snap.name, base and base.name)) or 0
        )
        return FakeFs('tank', source_names), fake, sent

    return make


def no_release(fake):
    return not any(cmd[:2] == ['zfs', 'release'] for cmd in fake.calls)


@pytest.mark.parametrize('func', [send.send_filesystem, send.send_filesystem_stepwise])
def test_held_snapshot_newer_than_base_blocks(setup, caplog, func):
    # source rotated X away; dest X is held (tag pilot230); newest common is B
    source, fake, sent = setup([A, B, C], [(A, 10, 0), (B, 20, 0), (X, 25, 1)], {f'{DEST}@{X}': ['pilot230']})
    with caplog.at_level(logging.INFO, logger='pyznap.send'):
        assert func(source, DEST) == 1
    assert sent == []
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert f'{DEST}@{X} (tags: pilot230)' in errors[0]
    assert f'newer than base {B}' in errors[0]
    assert f'move them to {DEST}@{B}' in errors[0]
    assert no_release(fake)
    list_cmd = fake.calls[0]
    assert list_cmd == ['zfs', 'list', '-H', '-p', '-o', 'name,createtxg,userrefs', '-t', 'snapshot', '-d', '1', DEST]
    assert fake.calls[1] == ['zfs', 'holds', '-H', f'{DEST}@{X}']


def test_several_held_snapshots_and_tags_in_one_error(setup, caplog):
    rows = [(B, 20, 0), (X, 25, 2), (OLD + 'x', 26, 1)]
    holds = {f'{DEST}@{X}': ['t1', 't2'], f'{DEST}@{OLD}x': ['t3']}
    source, fake, sent = setup([B, C], rows, holds)
    with caplog.at_level(logging.ERROR, logger='pyznap.send'):
        assert send.send_filesystem(source, DEST) == 1
    (error,) = [r.getMessage() for r in caplog.records]
    assert f'{DEST}@{X} (tags: t1, t2), {DEST}@{OLD}x (tags: t3)' in error
    assert fake.calls[1] == ['zfs', 'holds', '-H', f'{DEST}@{X}', f'{DEST}@{OLD}x']


def test_held_snapshot_older_than_base_does_not_block(setup):
    # dest keeps an older dest-only snapshot with a hold; receive -F does not touch it
    source, fake, sent = setup([B, C], [(OLD, 5, 1), (B, 20, 0)])
    assert send.send_filesystem(source, DEST) == 0
    assert sent == [(f'tank@{C}', f'tank@{B}')]
    assert not any(cmd[1] == 'holds' for cmd in fake.calls)


def test_hold_released_between_queries_proceeds(setup, caplog):
    # userrefs still counted the hold, but zfs holds no longer lists it
    source, fake, sent = setup([B, C], [(B, 20, 0), (X, 25, 1)], {})
    with caplog.at_level(logging.ERROR, logger='pyznap.send'):
        assert send.send_filesystem(source, DEST) == 0
    assert sent == [(f'tank@{C}', f'tank@{B}')]
    assert [cmd[1] for cmd in fake.calls] == ['list', 'holds']
    assert not caplog.records


def test_dest_only_snapshot_without_hold_proceeds(setup):
    source, fake, sent = setup([B, C], [(B, 20, 0), (X, 25, 0)])
    assert send.send_filesystem(source, DEST) == 0
    assert sent == [(f'tank@{C}', f'tank@{B}')]
    assert [cmd[1] for cmd in fake.calls] == ['list']


def test_no_query_when_all_dest_snapshots_are_common(setup):
    source, fake, sent = setup([A, B, C], [(A, 10, 0), (B, 20, 0)])
    assert send.send_filesystem(source, DEST) == 0
    assert sent == [(f'tank@{C}', f'tank@{B}')]
    assert fake.calls == []


@pytest.mark.parametrize('fail', ['list', 'holds'])
def test_failing_hold_query_warns_and_proceeds(setup, caplog, fail):
    source, fake, sent = setup([B, C], [(B, 20, 0), (X, 25, 1)], {f'{DEST}@{X}': ['t']}, fail=fail)
    with caplog.at_level(logging.WARNING, logger='pyznap.send'):
        assert send.send_filesystem(source, DEST) == 0
    assert sent == [(f'tank@{C}', f'tank@{B}')]
    assert any(r.levelno == logging.WARNING and 'Could not check holds' in r.getMessage() for r in caplog.records)
    assert not any(r.levelno == logging.ERROR for r in caplog.records)


# --- parsers ------------------------------------------------------------------------------


def test_snapshot_userrefs_parses_rows(monkeypatch):
    monkeypatch.setattr(
        zfs, 'check_output', lambda cmd, ssh=None: [[f'{DEST}@{B}', '20', '0'], [f'{DEST}@{X}', '25', '3']]
    )
    assert zfs.snapshot_userrefs(DEST) == [(f'{DEST}@{B}', 20, 0), (f'{DEST}@{X}', 25, 3)]


@pytest.mark.parametrize('row', [[f'{DEST}@{B}', '20'], [f'{DEST}@{B}', '-', '0'], [f'{DEST}@{B}', '20', '0', 'x']])
def test_snapshot_userrefs_rejects_malformed_row(monkeypatch, row):
    monkeypatch.setattr(zfs, 'check_output', lambda cmd, ssh=None: [row])
    with pytest.raises(ValueError):
        zfs.snapshot_userrefs(DEST)


def test_snapshot_hold_tags_maps_names(monkeypatch):
    out = [[f'{DEST}@{X}', 't1', 'date'], [f'{DEST}@{X}', 't2', 'date']]
    monkeypatch.setattr(zfs, 'check_output', lambda cmd, ssh=None: out)
    assert zfs.snapshot_hold_tags([f'{DEST}@{X}', f'{DEST}@{B}']) == {f'{DEST}@{X}': ['t1', 't2'], f'{DEST}@{B}': []}


def test_snapshot_hold_tags_rejects_malformed_row(monkeypatch):
    monkeypatch.setattr(zfs, 'check_output', lambda cmd, ssh=None: [[f'{DEST}@{X}']])
    with pytest.raises(ValueError):
        zfs.snapshot_hold_tags([f'{DEST}@{X}'])


def test_snapshot_hold_tags_empty_runs_nothing(monkeypatch):
    monkeypatch.setattr(zfs, 'check_output', Mock(side_effect=AssertionError))
    assert zfs.snapshot_hold_tags([]) == {}


# --- send_snap EBUSY hint -----------------------------------------------------------------


@pytest.mark.parametrize(
    'stderr, hint',
    [
        (b'cannot receive incremental stream: dataset is busy\n', True),
        (b'cannot receive incremental stream: destination has been modified\n', False),
    ],
)
def test_send_snap_busy_hint(monkeypatch, caplog, stderr, hint):
    monkeypatch.setattr(send, 'get_dry_run', lambda: False)
    snap = Mock()
    snap.ssh = None
    snap.stream_size.return_value = 0
    snap.send.return_value = Mock(stdout=Mock(), stderr=io.BytesIO(b''))
    recv = Mock(returncode=1, args=['zfs', 'receive'])
    recv.communicate.return_value = (b'', stderr)
    monkeypatch.setattr(send.zfs, 'receive', lambda **kw: recv)
    with caplog.at_level(logging.ERROR, logger='pyznap.send'):
        assert send.send_snap(snap, DEST, base=Mock()) == 2
    messages = [r.getMessage() for r in caplog.records]
    assert any('Error while sending to' in m for m in messages)
    assert any(f'{DEST} is busy' in m and f'zfs holds -r {DEST}' in m for m in messages) == hint
