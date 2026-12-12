"""send_config: a dest whose exclude rules match every dataset of the section is not opened (TASK-6).

gserver2: [tank/backup] (own retention, no dest) inherits the dest of [tank] together with its
exclude rules '*/backup*'; the inherited dest data/gs/backup does not exist and restricted ssh
refuses 'zfs get' on it, so every send failed. Descendants that do not match stay sent.
"""

import pytest

import pyznap.send as send
import pyznap.utils as utils

SETTINGS = {'matching': None}


class FakeFilesystem:
    def __init__(self, name):
        self.name = name
        self.ssh = None

    def __str__(self):
        return self.name

    def ispropval(self, prop, check='true'):
        return False


class FakeSSH:
    def __init__(self, user, host, port=22, key=None, compress=None):
        self.host, self.compress = host, compress
        FakeSSH.opened.append((host, compress))

    def close(self):
        pass


@pytest.fixture
def spy(monkeypatch):
    calls = {'open': [], 'sent': []}
    FakeSSH.opened = []
    monkeypatch.setattr(send, 'SSH', FakeSSH)
    monkeypatch.setattr(send.zfs, 'open', lambda name, ssh=None: calls['open'].append(name) or object())
    monkeypatch.setattr(send, 'send_filesystem', lambda fs, dest, **kw: calls['sent'].append((fs.name, dest)) or 0)
    return calls


def children(monkeypatch, *names):
    monkeypatch.setattr(send.zfs, 'find_exclude', lambda *a, **kw: [FakeFilesystem(n) for n in names])


def read(tmp_path, text):
    cfg = tmp_path / 'pyznap.conf'
    cfg.write_text(text)
    return utils.read_config(str(cfg))


def test_gserver2_excluded_section_does_not_open_inherited_dest(monkeypatch, tmp_path, spy):
    config = read(
        tmp_path,
        '[tank]\ndaily = 7\nsnap = yes\ndest = ssh:22:bk@host:data/gs\n'
        'exclude = tank/docker* */backup* */tmp tank\n\n'
        '[tank/backup]\nsnap = no\nclean = yes\ndaily = 3\n',
    )
    backup = next(c for c in config if c['name'] == 'tank/backup')
    assert backup['dest'] == ['ssh:22:bk@host:data/gs/backup']  # inheritance itself unchanged
    children(monkeypatch, 'tank/backup', 'tank/backup/old')
    send.send_config([backup], SETTINGS)
    assert spy['open'] == []
    assert spy['sent'] == []
    assert FakeSSH.opened == []


def test_unmatched_descendant_of_excluded_section_is_still_sent(monkeypatch, spy):
    children(monkeypatch, 'tank/tmp', 'tank/tmp/keep')
    send.send_config([{'name': 'tank/tmp', 'dest': ['b/tank/tmp'], 'exclude': [['*/tmp']]}], SETTINGS)
    assert spy['open'] == ['b/tank/tmp']
    assert spy['sent'] == [('tank/tmp/keep', 'b/tank/tmp/keep')]


def test_blank_exclude_slot_sends_everything_to_that_dest(monkeypatch, spy):
    children(monkeypatch, 'tank', 'tank/log')
    send.send_config([{'name': 'tank', 'dest': ['a/tank', 'b/tank'], 'exclude': [['*/log'], None]}], SETTINGS)
    assert spy['sent'] == [('tank', 'a/tank'), ('tank', 'b/tank'), ('tank/log', 'b/tank/log')]


def test_skipped_ssh_dest_consumes_its_per_dest_options(monkeypatch, spy):
    children(monkeypatch, 'tank/backup')
    conf = {
        'name': 'tank/backup',
        'dest': ['ssh:22:u@h1:p/backup', 'ssh:22:u@h2:q/backup'],
        'exclude': [['*/backup*'], None],
        'compress': ['lz4', 'gzip'],
        'raw_send': [False, True],
    }
    raw = []
    monkeypatch.setattr(send, 'send_filesystem', lambda fs, dest, **kw: raw.append((dest, kw['raw'])) or 0)
    send.send_config([conf], SETTINGS)
    assert FakeSSH.opened == [('h2', 'gzip')]
    assert raw == [('q/backup', True)]
