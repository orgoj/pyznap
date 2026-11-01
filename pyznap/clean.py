"""
pyznap.clean
~~~~~~~~~~~~~~

Clean snapshots.

:copyright: (c) 2018-2019 by Yannick Boetzel.
:license: GPLv3, see LICENSE for more details.
"""

import logging
from subprocess import CalledProcessError

import pyznap.pyzfs as zfs

from .process import DatasetBusyError, DatasetNotFoundError
from .ssh import SSH, SSHException
from .utils import SNAPSHOT_TYPES, parse_name, parse_snapname


def clean_snap(snap, output_handler=None):
    """Deletes a snapshot

    Parameters
    ----------
    snap : {ZFSSnapshot}
        Snapshot to destroy
    output_handler : {OutputHandler}, optional
        Output handler for JSON output

    Returns
    -------
    dict
        Operation result
    """

    logger = logging.getLogger(__name__)

    logger.info(f'Deleting snapshot {snap}...')

    operation = {'action': 'delete', 'snapshot': str(snap), 'status': 'success', 'error': None}

    try:
        snap.destroy()
    except DatasetBusyError as err:
        logger.error(err)
        operation['status'] = 'error'
        operation['error'] = str(err)
    except CalledProcessError as err:
        logger.error(f"Error while deleting snapshot {snap}: '{err.stderr.rstrip()}'...")
        operation['status'] = 'error'
        operation['error'] = err.stderr.rstrip()
    except KeyboardInterrupt:
        logger.error(f'KeyboardInterrupt while cleaning snapshot {snap}...')
        operation['status'] = 'error'
        operation['error'] = 'KeyboardInterrupt'
        raise

    if output_handler:
        output_handler.add_operation(operation)

    return operation


def clean_filesystem(filesystem, conf, output_handler=None):
    """Deletes snapshots of a single filesystem according to conf.

    Parameters:
    ----------
    filesystem : {ZFSFilesystem}
        Filesystem to clean
    conf : {dict}
        Config entry with snapshot strategy
    output_handler : {OutputHandler}, optional
        Output handler for JSON output
    """

    logger = logging.getLogger(__name__)
    logger.debug(f'Cleaning snapshots on {filesystem}...')

    # catch exception if dataset was destroyed since pyznap was started
    try:
        fs_snapshots = filesystem.snapshots()
    except (DatasetNotFoundError, DatasetBusyError) as err:
        logger.error(f'Error while opening {filesystem}: {err}...')
        return 1
    # only snapshots made by pyznap; sanoid 'autosnap' ones only on explicit clean_autosnap=yes.
    # Names that do not fully parse (manual, other tools) are never deleted.
    prefixes = ('pyznap', 'autosnap') if conf.get('clean_autosnap') else ('pyznap',)
    snapshots = {t: [] for t in SNAPSHOT_TYPES}
    for position, snap in enumerate(fs_snapshots):
        parsed = parse_snapname(snap.name.split('@', 1)[1]) if '@' in snap.name else None
        if parsed and parsed[0] in prefixes:
            snapshots[parsed[1]].append((parsed[2], position, snap))

    for stype in reversed(SNAPSHOT_TYPES):
        keep = conf.get(stype)
        if keep is None:  # retention not configured for this type: keep all
            continue
        # newest first by the time in the name (epoch), never by the listing order: old local
        # and new UTC names do not sort lexically by time. Ties keep the listing order.
        newest_first = sorted(snapshots[stype], key=lambda item: (item[0], item[1]), reverse=True)
        for _epoch, _position, snap in newest_first[keep:]:
            clean_snap(snap, output_handler)


def clean_config(config, settings=None, output_handler=None):
    """Deletes old snapshots according to strategies given in config. Goes through each config,
    opens up ssh connection if necessary and then recursively calls clean_filesystem.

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
    logger.info('Cleaning snapshots...')

    for conf in config:
        if not conf.get('clean', None):
            logger.debug('Ignore config from clean {}...'.format(conf['name']))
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
        else:
            # Clean snapshots of parent filesystem - ignore exclude property for top fs
            clean_filesystem(children[0], conf, output_handler)
            # Clean snapshots of all children that don't have a seperate config entry
            for child in children[1:]:
                if snap_exclude_property and child.ispropval(snap_exclude_property, check='false'):
                    logger.debug(f'Ignore dataset {child.name:s}, have property {snap_exclude_property:s}=false')
                else:
                    clean_filesystem(child, conf, output_handler)
        finally:
            if ssh:
                ssh.close()
