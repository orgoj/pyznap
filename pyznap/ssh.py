"""
pyznap.ssh
~~~~~~~~~~~~~~

ssh connection.

:copyright: (c) 2018-2019 by Yannick Boetzel.
:license: GPLv3, see LICENSE for more details.
"""

import logging
import os
import subprocess as sp
from datetime import datetime

from .process import run


class SSHException(Exception):
    """General ssh exception to be raised if anything fails"""

    pass


class SSH:
    """SSH class.

    Attributes
    ------
    logger : {logging.logger}
        logger to use
    user : {str}
        User to use
    host : {str}
        Host to connect to
    key : {str}
        Path to keyfile
    port : {int}
        Port number to connect to
    socket : {str}
        Path to socket file (used with '-o ControlPath')
    cmd : {list of str}
        ssh command to use with subprocess
    """

    def __init__(self, user, host, key=None, port=22, compress=None):
        """Initializes SSH class.

        Parameters
        ----------
        user : {str}
            User to use
        host : {str}
            Host to connect to
        key : {str}, optional
            Path to keyfile (the default is None, meaning the standard location
            '~/.ssh/id_rsa' will be checked)
        port : {int}, optional
            Port number to connect to (the default is 22)

        Raises
        ------
        FileNotFoundError
            If keyfile does not exist
        SSHException
            General exception raised if anything goes wrong during ssh connection
        """

        self._closed = False
        self.logger = logging.getLogger(__name__)
        self.user = user
        self.host = host
        self.port = port
        # Initialize for __repr__ before connection check
        self.compress = None
        self.decompress = None
        self.socket = '/tmp/pyznap_{:s}@{:s}:{:d}_{:s}'.format(
            self.user, self.host, self.port, datetime.now().strftime('%Y-%m-%d_%H:%M:%S')
        )
        # Find SSH key: explicit key > ed25519 > rsa
        if key:
            self.key = key
        elif os.path.isfile(os.path.expanduser('~/.ssh/id_ed25519')):
            self.key = os.path.expanduser('~/.ssh/id_ed25519')
        else:
            self.key = os.path.expanduser('~/.ssh/id_rsa')

        if not os.path.isfile(self.key):
            self.logger.error(f'{self.key} is not a valid ssh key file...')
            raise FileNotFoundError(self.key)

        self.cmd = [
            'ssh',
            '-i',
            self.key,
            '-o',
            'ControlMaster=auto',
            '-o',
            'ControlPersist=1m',
            '-o',
            f'ControlPath={self.socket:s}',
            '-p',
            str(self.port),
            '-o',
            'ServerAliveInterval=30',
            f'{self.user:s}@{self.host:s}',
        ]

        self.logger.log(8, f'SSH: init socket={self.socket}')

        # setup ControlMaster. Process will hang if we call Popen with stderr=sp.PIPE, see
        # https://lists.mindrot.org/pipermail/openssh-unix-dev/2014-January/031976.html
        try:
            run(['exit'], timeout=10, ssh=self, stderr=sp.DEVNULL)
        except (sp.CalledProcessError, sp.TimeoutExpired):
            pass

        # check if ssh connection is up
        try:
            run(['exit'], timeout=5, check=True, stdout=sp.PIPE, stderr=sp.PIPE, ssh=self)
        except (sp.CalledProcessError, sp.TimeoutExpired) as err:
            message = err.stderr.rstrip().decode() if hasattr(err, 'stderr') else err

            self.logger.error(f'Error while connecting to {self.user:s}@{self.host:s}: {message}...')
            self.close()
            raise SSHException(message) from err

        # set up compression
        self.compress, self.decompress = self.setup_compression(compress)
        # set up mbuffer
        self.mbuffer = self.setup_mbuffer()
        # set up pv
        self.pv = self.setup_pv()

    def __str__(self):
        return f'{self.user:s}@{self.host:s}:{self.port:d}'

    def __repr__(self):
        return f'{self.user:s}@{self.host:s}:{self.port:d} (compress={str(self.compress):s}:{str(self.decompress):s})'

    def setup_compression(self, _type):
        """Checks if compression algo is available on source and dest.

        Parameters
        ----------
        _type : {str}
            Type of compression to use

        Returns
        -------
        tuple(List(str))
            Tuple of compress/decompress commands to use, (None, None) if compression is not available
        """

        if _type is None or _type.lower() == 'none':
            return None, None

        # compress/decompress commands of different compression tools
        algos = {
            'gzip': (['gzip', '-3'], ['gzip', '-dc']),
            'lzop': (['lzop'], ['lzop', '-dfc']),
            'bzip2': (['bzip2'], ['bzip2', '-dfc']),
            'pigz': (['pigz'], ['pigz', '-dc']),
            'xz': (['xz'], ['xz', '-d']),
            'lz4': (['lz4'], ['lz4', '-dc']),
        }

        if _type not in algos:
            self.logger.warning(f'Compression method {_type:s} not supported. Will continue without...')
            return None, None

        from pyznap.utils import exists

        # check if compression is available on source and dest
        if not exists(_type):
            self.logger.warning(f'{_type:s} does not exist, continuing without compression...')
            return None, None
        if not exists(_type, ssh=self):
            self.logger.warning(
                f'{_type:s} does not exist on {self.user:s}@{self.host:s}, continuing without compression...'
            )
            return None, None

        self.logger.log(8, f'SSH: use compression {_type:s}')

        return algos[_type]

    def setup_mbuffer(self):
        """Checks if mbuffer is available on host

        Returns
        -------
        List(str)
            mbuffer command to use on host
        """

        from pyznap.utils import exists

        if 'PYZNAP_DISABLE_MBUFFER' not in os.environ and exists('mbuffer', ssh=self):
            return lambda mem: ['mbuffer', '-q', '-s', '128K', '-m', f'{mem:d}M']
        else:
            return None

    def setup_pv(self):
        """Checks if pv is available on host

        Returns
        -------
        List(str)
            pv command to use on host
        """

        from pyznap.utils import exists

        if 'PYZNAP_DISABLE_PV' not in os.environ and exists('pv', ssh=self):
            return lambda size: ['pv', '-f', '-w', '100', '-s', str(size)]
        else:
            return None

    def close(self):
        """Closes the ssh connection by invoking '-O exit' (deletes socket file)"""

        # no cmd yet: __init__ failed before the ssh command was built (e.g. missing key)
        if self._closed or not hasattr(self, 'cmd'):
            return
        self.logger.log(8, f'SSH: close socket={self.socket}')
        try:
            run(['-O', 'exit'], timeout=5, stderr=sp.PIPE, ssh=self)
            self._closed = True
        except (sp.CalledProcessError, sp.TimeoutExpired):
            pass

    def __del__(self):
        self.close()
