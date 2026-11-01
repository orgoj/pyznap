"""Regression tests for the 2026-11 review and the vasek3 pilot (unprivileged: no real zfs/ssh)."""

import logging
import socket
import sys
import time
from datetime import datetime, timezone
from subprocess import CalledProcessError

import pytest
from freezegun import freeze_time

import pyznap.clean as clean
import pyznap.main as main
import pyznap.process
import pyznap.pyzfs as pyzfs
import pyznap.send as send
import pyznap.take as take
import pyznap.utils as utils
from pyznap.process import CompletedProcess
from pyznap.ssh import SSH

SETTINGS = {'matching': None}


# --- fakes ----------------------------------------------------------------------------------


class FakeSnapshot:
    def __init__(self, name, log):
        self.name = name
        self.ssh = None
        self._log = log

    def __str__(self):
        return self.name

    def destroy(self):
        self._log.append(('destroy', self.name))


class FakeFilesystem:
    def __init__(self, name, snapnames=(), props=None):
        self.name = name
        self.ssh = None
        self.log = []
        self.props = props or {}
        self._snaps = [FakeSnapshot(name + '@' + s, self.log) for s in snapnames]

    def __str__(self):
        return self.name

    def snapshots(self):
        return list(self._snaps)

    def snapshot(self, snapname):
        self.log.append(('snapshot', self.name + '@' + snapname))
        self._snaps.append(FakeSnapshot(self.name + '@' + snapname, self.log))

    def ispropval(self, prop, check='true'):
        return self.props.get(prop, '') == check


@pytest.fixture(autouse=True)
def no_subprocess(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f'unexpected subprocess in unprivileged test: {args!r}')

    monkeypatch.setattr(pyznap.process.sp, 'Popen', refuse)


@pytest.fixture
def tz(monkeypatch):
    """Set the process time zone (TZ + tzset), restored after the test"""

    def _set(zone):
        monkeypatch.setenv('TZ', zone)
        time.tzset()

    yield _set
    monkeypatch.undo()
    time.tzset()


def epoch(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp())


def destroyed(fs):
    return [name for action, name in fs.log if action == 'destroy']


def taken(fs):
    return [name.split('@', 1)[1] for action, name in fs.log if action == 'snapshot']


# --- snapshot names (decision C: UTC names) -------------------------------------------------


def test_make_snapname_is_utc_with_z():
    assert utils.make_snapname('hourly', epoch('2026-10-25T00:30:00')) == 'pyznap_2026-10-25_00:30:00Z_hourly'


@pytest.mark.parametrize('zone', ['Europe/Prague', 'UTC'])
def test_parse_utc_name_independent_of_tz(tz, zone):
    tz(zone)
    assert utils.parse_snapname('pyznap_2024-02-29_23:59:59Z_daily') == (
        'pyznap',
        'daily',
        epoch('2024-02-29T23:59:59'),
    )


def test_parse_old_local_name_uses_host_tz(tz):
    tz('Europe/Prague')
    # 2026-07-01 12:00 CEST = 10:00 UTC; sanoid names are local too
    assert utils.parse_snapname('pyznap_2026-07-01_12:00:00_hourly')[2] == epoch('2026-07-01T10:00:00')
    assert utils.parse_snapname('autosnap_2026-01-01_12:00:00_daily') == (
        'autosnap',
        'daily',
        epoch('2026-01-01T11:00:00'),
    )


@pytest.mark.parametrize(
    'name',
    [
        'pyznap_keep_daily',
        'pyznap_manual_2026-01-01_00:00:00_daily',
        'pyznap_2026-02-30_00:00:00_daily',  # invalid date
        'pyznap_2026-01-01_00:00:00_minutely',  # unknown type
        'zfs-auto-snap_daily-2026-01-01-0000',
        'before-upgrade',
    ],
)
def test_parse_rejects_other_names(name):
    assert utils.parse_snapname(name) is None


# --- take: UTC periods, DST, month end, leap day, old local names ---------------------------

CONF_HOURLY = dict.fromkeys(utils.SNAPSHOT_TYPES, 0) | {'hourly': 24}


@pytest.mark.parametrize('zone', ['Europe/Prague', 'UTC'])
def test_take_hourly_across_dst_fall_back_has_unique_names(tz, zone):
    tz(zone)
    fs = FakeFilesystem('tank/data')
    # 2026-10-25: 00:30Z = 02:30 CEST and 01:30Z = 02:30 CET (same local wall time)
    for now in ('2026-10-25T00:30:00', '2026-10-25T00:45:00', '2026-10-25T01:30:00'):
        with freeze_time(now + 'Z'):
            take.take_filesystem(fs, CONF_HOURLY)
    assert taken(fs) == ['pyznap_2026-10-25_00:30:00Z_hourly', 'pyznap_2026-10-25_01:30:00Z_hourly']


@pytest.mark.parametrize('zone', ['Europe/Prague', 'UTC'])
def test_take_hourly_across_dst_spring_forward(tz, zone):
    tz(zone)
    fs = FakeFilesystem('tank/data')
    # 2026-03-29 00:59Z = 01:59 CET, 01:00Z = 03:00 CEST
    for now in ('2026-03-29T00:59:00', '2026-03-29T01:00:00'):
        with freeze_time(now + 'Z'):
            take.take_filesystem(fs, CONF_HOURLY)
    assert taken(fs) == ['pyznap_2026-03-29_00:59:00Z_hourly', 'pyznap_2026-03-29_01:00:00Z_hourly']


@pytest.mark.parametrize(
    'last, now, due',
    [
        ('2024-02-29_23:00:00Z', '2024-03-01T00:00:00', True),  # leap day -> new month
        ('2026-01-31_12:00:00Z', '2026-02-01T00:00:00', True),  # month end
        ('2026-02-28_00:00:00Z', '2026-02-28T23:59:59', False),  # same month
    ],
)
@pytest.mark.parametrize('zone', ['Europe/Prague', 'UTC'])
def test_take_monthly_boundaries(tz, zone, last, now, due):
    tz(zone)
    conf = dict.fromkeys(utils.SNAPSHOT_TYPES, 0) | {'monthly': 12}
    fs = FakeFilesystem('tank/data', [f'pyznap_{last}_monthly'])
    with freeze_time(now + 'Z'):
        take.take_filesystem(fs, conf)
    assert bool(taken(fs)) is due


def test_take_reads_old_local_names(tz):
    tz('Europe/Prague')
    # old local name 13:30 CET = 12:30 UTC
    fs = FakeFilesystem('tank/data', ['pyznap_2026-11-01_13:30:00_hourly'])
    with freeze_time('2026-11-01T12:45:00Z'):
        take.take_filesystem(fs, CONF_HOURLY)
    assert taken(fs) == []
    with freeze_time('2026-11-01T13:05:00Z'):
        take.take_filesystem(fs, CONF_HOURLY)
    assert taken(fs) == ['pyznap_2026-11-01_13:05:00Z_hourly']


# --- clean (decision B) ---------------------------------------------------------------------

DAILY = [
    'pyznap_2026-10-29_00:00:00_daily',  # old local names, oldest first (zfs creation order)
    'pyznap_2026-10-30_00:00:00_daily',
    'pyznap_2026-10-31_00:00:00Z_daily',  # new UTC names
    'pyznap_2026-11-01_00:00:00Z_daily',
]
FOREIGN = [
    'autosnap_2026-10-01_00:00:00_daily',
    'pyznap_keep_daily',
    'zfs-auto-snap_daily-2026-10-01-0000',
    'before-upgrade',
]


def clean_conf(**kw):
    return dict.fromkeys(utils.SNAPSHOT_TYPES) | kw


def test_clean_keeps_newest_and_never_foreign():
    fs = FakeFilesystem('tank/data', FOREIGN[:2] + DAILY + FOREIGN[2:])
    clean.clean_filesystem(fs, clean_conf(daily=2))
    assert destroyed(fs) == ['tank/data@' + n for n in DAILY[1::-1]]
    assert all('@' in n and n.split('@', 1)[1] for n in destroyed(fs))
    for name in DAILY[2:] + FOREIGN:
        assert 'tank/data@' + name not in destroyed(fs)


@pytest.mark.parametrize('zone', ['Europe/Prague', 'UTC'])
def test_clean_keeps_newest_by_name_time_not_listing_order(tz, zone):
    # review finding: in Prague the old local 2026-01-01_00:30 (= 2025-12-31 23:30Z) sorts after
    # the newer UTC 2025-12-31_23:45Z by name; a name-ordered listing must not decide
    tz(zone)
    old_local = 'pyznap_2026-01-01_00:30:00_daily'
    new_utc = 'pyznap_2025-12-31_23:45:00Z_daily' if zone == 'Europe/Prague' else 'pyznap_2026-01-01_00:45:00Z_daily'
    older = 'pyznap_2025-12-30_00:00:00Z_daily'
    for listing in ([older, new_utc, old_local], [old_local, new_utc, older], [new_utc, older, old_local]):
        fs = FakeFilesystem('tank/data', listing)
        clean.clean_filesystem(fs, clean_conf(daily=1))
        assert destroyed(fs) == ['tank/data@' + old_local, 'tank/data@' + older]


def test_clean_autosnap_only_with_explicit_option():
    fs = FakeFilesystem('tank/data', FOREIGN + DAILY)
    clean.clean_filesystem(fs, clean_conf(daily=4, clean_autosnap=True))
    assert destroyed(fs) == ['tank/data@' + FOREIGN[0]]


def test_clean_unset_type_keeps_all():
    hourly = [f'pyznap_2026-11-01_{h:02d}:00:00Z_hourly' for h in range(5)]
    fs = FakeFilesystem('tank/data', hourly + DAILY)
    clean.clean_filesystem(fs, clean_conf(daily=0))  # hourly unset
    assert destroyed(fs) == ['tank/data@' + n for n in DAILY[::-1]]


def test_read_config_clean_autosnap_inherited(tmp_path):
    cfg = tmp_path / 'pyznap.conf'
    cfg.write_text('[tank]\nclean = yes\ndaily = 1\nclean_autosnap = yes\n\n[tank/sub]\nhourly = 2\n')
    parent, child = utils.read_config(str(cfg))
    assert child['clean_autosnap'] is True


# --- config: child section inherits the parent's dest (decision A) --------------------------


def write_config(tmp_path, text):
    cfg = tmp_path / 'pyznap.conf'
    cfg.write_text(text)
    return {c['name']: c for c in utils.read_config(str(cfg))}


def test_child_without_dest_inherits_mapped_dest(tmp_path):
    config = write_config(
        tmp_path,
        '[ssh::root@src:tank]\ndest = backup/tank, ssh:22:root@bk:pool/tank\ncompress = lz4, none\n'
        'exclude = */tmp, */log\nsend_exclude_property = com.sun:auto-snapshot\n\n'
        '[ssh::root@src:tank/tmp/klon]\ndaily = 3\n\n'
        '[ssh::root@src:tank/own]\ndest = other/own\n',
    )
    parent = config['ssh::root@src:tank']
    child = config['ssh::root@src:tank/tmp/klon']
    assert child['dest'] == ['backup/tank/tmp/klon', 'ssh:22:root@bk:pool/tank/tmp/klon']
    assert child['compress'] == ['lz4', 'none']
    assert child['exclude'] == [['*/tmp'], ['*/log']]
    assert child['compress'] is not parent['compress']
    assert config['ssh::root@src:tank/own']['dest'] == ['other/own']
    assert config['ssh::root@src:tank/own']['compress'] is None


def test_grandchild_and_root_section_dest(tmp_path):
    config = write_config(tmp_path, '[//]\ndest = backup\n\n[tank]\ndaily = 1\n\n[tank/a/b]\ndaily = 1\n')
    assert config['tank']['dest'] == ['backup/tank']
    assert config['tank/a/b']['dest'] == ['backup/tank/a/b']


def test_inherited_send_last_snapshot_is_not_shared(tmp_path):
    config = write_config(tmp_path, '[tank]\nsend_last_snapshot = daily\ndest = b/tank\n\n[tank/sub]\ndest = b/sub\n')
    assert config['tank/sub']['send_last_snapshot'] == ['daily']
    assert config['tank/sub']['send_last_snapshot'] is not config['tank']['send_last_snapshot']


# --- send_config ----------------------------------------------------------------------------


@pytest.fixture
def send_spy(monkeypatch):
    sent = []
    monkeypatch.setattr(send.zfs, 'open', lambda name, ssh=None: object())
    monkeypatch.setattr(send, 'send_filesystem', lambda fs, dest, **kw: sent.append((fs.name, dest)) or 0)
    return sent


def test_send_maps_only_leading_source_name(monkeypatch, send_spy):
    children = [FakeFilesystem(n) for n in ('data', 'data/database', 'data/database/data')]
    monkeypatch.setattr(send.zfs, 'find_exclude', lambda *a, **kw: children)
    send.send_config([{'name': 'data', 'dest': ['backup/data']}], SETTINGS)
    assert send_spy == [
        ('data', 'backup/data'),
        ('data/database', 'backup/data/database'),
        ('data/database/data', 'backup/data/database/data'),
    ]


def test_send_exclude_property_ignored_for_configured_fs(monkeypatch, send_spy, caplog):
    # pilot vasek3: section for a clone with com.sun:auto-snapshot=false, property inherited
    prop = 'com.sun:auto-snapshot'
    clone = FakeFilesystem('tank/tmp/klon', props={prop: 'false'})
    child = FakeFilesystem('tank/tmp/klon/sub', props={prop: 'false'})
    monkeypatch.setattr(send.zfs, 'find_exclude', lambda *a, **kw: [clone, child])
    conf = {'name': 'tank/tmp/klon', 'dest': ['backup/klon'], 'send_exclude_property': prop}
    with caplog.at_level(logging.INFO, logger='pyznap.send'):
        send.send_config([conf], SETTINGS)
    assert send_spy == [('tank/tmp/klon', 'backup/klon')]
    assert any(r.levelno == logging.INFO and 'Not sending tank/tmp/klon/sub' in r.getMessage() for r in caplog.records)


class BrokenDest:
    def __init__(self, stderr):
        self.stderr = stderr

    def getprops(self):
        raise CalledProcessError(255, ['zfs', 'get'], stderr=self.stderr)


@pytest.mark.parametrize(
    'stderr, rc',
    [('ssh: connect to host bk port 22: Connection refused\n', 2), ('cannot open tank: permission denied\n', 1)],
)
def test_send_filesystem_dest_read_error_returns_code(monkeypatch, stderr, rc):
    monkeypatch.setattr(send, 'check_recv', lambda name, ssh=None: False)
    monkeypatch.setattr(send.zfs, 'open', lambda name, ssh=None: BrokenDest(stderr))
    source = FakeFilesystem('tank', ['pyznap_2026-10-01_00:00:00Z_daily'])
    assert send.send_filesystem(source, 'backup/tank') == rc


# --- take/clean reuse their own ssh connection ----------------------------------------------


class FakeSSH:
    instances = []

    def __init__(self, user, host, port=22, key=None, compress=None):
        self.user, self.host = user, host
        FakeSSH.instances.append(self)

    def close(self):
        pass


@pytest.mark.parametrize(
    'module, func, per_fs', [(take, 'take_config', 'take_filesystem'), (clean, 'clean_config', 'clean_filesystem')]
)
def test_config_runs_pass_their_ssh_to_find_exclude(monkeypatch, module, func, per_fs):
    FakeSSH.instances = []
    got = {}

    def find_exclude(conf, config, ssh=None, matching=None):
        got['ssh'] = ssh
        return [FakeFilesystem('tank')]

    monkeypatch.setattr(module, 'SSH', FakeSSH)
    monkeypatch.setattr(module.zfs, 'find_exclude', find_exclude)
    monkeypatch.setattr(module, per_fs, lambda fs, conf, output_handler=None: None)
    conf = {'name': 'ssh:22:root@host:tank', 'key': None, 'snap': True, 'clean': True}
    getattr(module, func)([conf], SETTINGS)
    assert len(FakeSSH.instances) == 1
    assert got['ssh'] is FakeSSH.instances[0]


# --- small robustness fixes -----------------------------------------------------------------


@pytest.mark.parametrize(
    'ps, fsname, running',
    [
        ('sh -c lzop -dfc | zfs receive -F -u tank/backup\n', 'tank/backup', True),
        ("zfs receive -F -u -s 'tank/my backup'\n", 'tank/my backup', True),
        ('zfs recv -F pool/tank/backup\n', 'tank/backup', False),
        ('zfs receive -F -u tank/myXbackup\n', 'tank/my.backup', False),
        ('zfs receive -F -u tank/backup/child\n', 'tank/backup', False),
        ('vim tank/backup\n', 'tank/backup', False),
    ],
)
def test_check_recv_matches_exact_dataset(monkeypatch, ps, fsname, running):
    class Out:
        stdout = 'init\n' + ps + 'bash\n'

    monkeypatch.setattr(utils, 'run', lambda *a, **kw: Out())
    assert utils.check_recv(fsname) is running


def test_check_returncode_empty_stderr_raises_called_process_error():
    with pytest.raises(CalledProcessError):
        CompletedProcess(['zfs', 'list'], 1, '', '').check_returncode()


def test_ssh_close_without_cmd_is_noop(tmp_path):
    with pytest.raises(FileNotFoundError):
        SSH('root', 'host', key=str(tmp_path / 'missing'))
    obj = SSH.__new__(SSH)
    obj._closed = False
    obj.close()  # raised AttributeError ('cmd') before


# --- syslog (pilot problem 1) ---------------------------------------------------------------


@pytest.fixture
def clean_logging():
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)
    pyzfs.set_progress(None)


def run_main(monkeypatch, tmp_path, syslog_address, argv_extra=()):
    cfg = tmp_path / 'pyznap.conf'
    cfg.write_text('[tank]\ndest = backup/tank\n')
    calls = []

    def fake_send_config(config, settings=None):
        logging.getLogger('pyznap.send').info('tank/data is up to date...')
        calls.append(pyzfs.PROGRESS)

    monkeypatch.setattr(main, 'send_config', fake_send_config)
    monkeypatch.setattr(main, 'SYSLOG_ADDRESS', syslog_address)
    monkeypatch.setattr(sys, 'argv', ['pyznap', '-q', '--syslog', *argv_extra, '--config', str(cfg), 'send'])
    return main._main(), calls


def test_send_with_syslog_logs_info_and_disables_pv(monkeypatch, tmp_path, clean_logging, capsys):
    address = str(tmp_path / 'log.sock')
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.bind(address)
    server.settimeout(1)
    try:
        rc, calls = run_main(monkeypatch, tmp_path, address)
        messages = []
        server.setblocking(False)
        while True:
            try:
                messages.append(server.recv(65536).decode())
            except BlockingIOError:
                break
    finally:
        server.close()
    assert rc == 0
    # -q --syslog: progress (pv) off although the root level is INFO; pv lines went to cron mail
    assert calls == [False]
    assert logging.getLogger().level == logging.INFO
    assert any('pyznap: [INFO] tank/data is up to date...' in m for m in messages)
    assert 'up to date' not in capsys.readouterr().out


def test_send_without_syslog_socket_still_runs(monkeypatch, tmp_path, clean_logging, capsys):
    rc, calls = run_main(monkeypatch, tmp_path, str(tmp_path / 'missing.sock'))
    assert calls == [False]  # send ran
    assert rc == 1  # the syslog error is reported
    assert 'Could not connect to syslog' in capsys.readouterr().err


@pytest.mark.parametrize('progress, has_pv', [(False, False), (True, True)])
def test_zfs_send_pv_follows_progress_setting(monkeypatch, clean_logging, progress, has_pv):
    started = []
    monkeypatch.setattr(pyznap.pyzfs.sp, 'Popen', lambda cmd, **kw: started.append(cmd))
    monkeypatch.setattr(pyzfs, 'PV', lambda size: ['pv', '-s', str(size)])
    monkeypatch.setattr(pyzfs.ZFSSnapshot, 'stream_size', lambda self, **kw: 8 * 1024**2)
    logging.getLogger().setLevel(logging.INFO)  # as with --syslog
    pyzfs.set_progress(progress)
    pyzfs.ZFSSnapshot('tank@pyznap_2026-11-01_00:00:00Z_daily').send()
    assert ('| pv ' in started[0][-1]) is has_pv
