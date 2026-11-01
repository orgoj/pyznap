"""
pyznap.take
~~~~~~~~~~~~~~

Take snapshots.

:copyright: (c) 2018-2019 by Yannick Boetzel.
:license: GPLv3, see LICENSE for more details.
"""

import logging
import time
from datetime import datetime, timedelta, timezone
from subprocess import CalledProcessError

import pyznap.pyzfs as zfs

from .process import DatasetBusyError, DatasetExistsError, DatasetNotFoundError
from .ssh import SSH, SSHException
from .utils import SNAPSHOT_TYPES, make_snapname, parse_name, parse_snapname


def take_snap(filesystem, _type, output_handler=None):
    """Takes a snapshot of type '_type'

    Parameters
    ----------
    filesystem : {ZFSFilesystem}
        Filesystem to take snapshot of
    _type : {str}
        Type of snapshot to take
    output_handler : {OutputHandler}, optional
        Output handler for JSON output

    Returns
    -------
    dict or None
        Operation result if output_handler is provided
    """

    logger = logging.getLogger(__name__)

    name = make_snapname(_type, time.time())  # UTC name: unique across DST changes
    snap_full_name = f'{filesystem}@{name:s}'

    logger.info(f'Taking snapshot {snap_full_name}...')

    operation = {
        'action': 'create',
        'filesystem': str(filesystem),
        'snapshot': name,
        'type': _type,
        'status': 'success',
        'error': None,
    }

    try:
        filesystem.snapshot(snapname=name)
    except (DatasetBusyError, DatasetExistsError) as err:
        logger.error(err)
        operation['status'] = 'error'
        operation['error'] = str(err)
    except CalledProcessError as err:
        error_msg = f"Error while taking snapshot {snap_full_name}: '{err.stderr.rstrip()}'..."
        logger.error(error_msg)
        operation['status'] = 'error'
        operation['error'] = err.stderr.rstrip()
    except KeyboardInterrupt:
        logger.error(f'KeyboardInterrupt while taking snapshot {snap_full_name}...')
        operation['status'] = 'error'
        operation['error'] = 'KeyboardInterrupt'
        raise

    if output_handler:
        output_handler.add_operation(operation)

    return operation


def take_filesystem(filesystem, conf, output_handler=None):
    """Takes snapshots of a single filesystem according to conf.

    Parameters:
    ----------
    filesystem : {ZFSFilesystem}
        Filesystem to take snapshot of
    conf : {dict}
        Config entry with snapshot strategy
    output_handler : {OutputHandler}, optional
        Output handler for JSON output
    """

    logger = logging.getLogger(__name__)
    logger.debug(f'Taking snapshots on {filesystem}...')

    # catch exception if dataset was destroyed since pyznap was started
    try:
        fs_snapshots = filesystem.snapshots()
    except (DatasetNotFoundError, DatasetBusyError) as err:
        logger.error(f'Error while opening {filesystem}: {err}...')
        return 1

    # newest snapshot time per type (UTC), from pyznap (UTC or old local names) and sanoid names
    last = {}
    for snap in fs_snapshots:
        parsed = parse_snapname(snap.name.split('@', 1)[1]) if '@' in snap.name else None
        if parsed:
            _prefix, snap_type, epoch = parsed
            last[snap_type] = max(last.get(snap_type, epoch), epoch)

    now = datetime.fromtimestamp(time.time(), tz=timezone.utc)
    # period keys in UTC: a new snapshot is due when the period changed or the interval passed
    periods = {
        'yearly': (lambda t: t.year, None),
        'monthly': (lambda t: (t.year, t.month), timedelta(days=31)),
        'weekly': (lambda t: t.isocalendar()[:2], timedelta(days=7)),
        'daily': (lambda t: t.date(), timedelta(days=1)),
        'hourly': (lambda t: (t.date(), t.hour), timedelta(hours=1)),
        'frequent': (lambda t: (t.date(), t.hour, t.minute), timedelta(minutes=1)),
    }
    for snap_type in reversed(SNAPSHOT_TYPES):
        if not conf[snap_type]:
            continue
        key, interval = periods[snap_type]
        if snap_type not in last:
            due = True
        else:
            last_time = datetime.fromtimestamp(last[snap_type], tz=timezone.utc)
            due = key(last_time) != key(now) or (interval is not None and now - last_time > interval)
        if due:
            take_snap(filesystem, snap_type, output_handler)


def take_config(config, settings=None, output_handler=None):
    """Takes snapshots according to strategy given in config.

    Parameters:
    ----------
    config : {list of dict}
        Full config list containing all strategies for different filesystems
    settings : {dict}, optional
        Additional settings
    output_handler : {OutputHandler}, optional
        Output handler for JSON output
    """

    if settings is None:
        settings = {}
    logger = logging.getLogger(__name__)
    logger.info('Taking snapshots...')

    for conf in config:
        if not conf.get('snap', None):
            logger.debug('Ignore config from snap {}...'.format(conf['name']))
            continue
        logger.debug('Process config {}...'.format(conf['name']))

        name = conf['name']
        try:
            _type, fsname, user, host, port = parse_name(name)
        except ValueError as err:
            logger.error(f'Could not parse {name:s}: {err}...')
            continue

        if _type == 'ssh':
            try:
                ssh = SSH(user, host, port=port, key=conf['key'])
            except (FileNotFoundError, SSHException):
                continue
            name_log = f'{user:s}@{host:s}:{fsname:s}'
        else:
            ssh = None
            name_log = fsname

        snap_exclude_property = conf.get('snap_exclude_property')

        try:
            # Children includes the base filesystem (named 'fsname')
            children = zfs.find_exclude(conf, config, ssh=ssh, matching=settings.get('matching'))
        except DatasetNotFoundError:
            if conf.get('ignore_not_existing'):
                logger.warning(f'Dataset {name_log:s} does not exist...')
            else:
                logger.error(f'Dataset {name_log:s} does not exist...')
            continue
        except ValueError as err:
            logger.error(err)
            continue
        except CalledProcessError as err:
            logger.error(f"Error while opening {name_log:s}: '{err.stderr.rstrip():s}'...")
            continue
        else:
            # Take recursive snapshot of parent filesystem - ignore exclude property for top fs
            take_filesystem(children[0], conf, output_handler)
            # Take snapshot of all children that don't have all snapshots yet
            for child in children[1:]:
                if snap_exclude_property and child.ispropval(snap_exclude_property, check='false'):
                    logger.debug(f'Ignore dataset {child.name:s}, have property {snap_exclude_property:s}=false')
                else:
                    take_filesystem(child, conf, output_handler)
        finally:
            if ssh:
                ssh.close()
