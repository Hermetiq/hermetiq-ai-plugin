"""Verify the audit wrapper's controls using only synthetic, trusted probes."""
import errno
import os
from pathlib import Path
import resource
import socket
import sys


def main():
    for namespace, outer in zip(('net', 'user', 'pid', 'mnt', 'ipc', 'uts', 'cgroup'), sys.argv[1:], strict=True):
        assert os.readlink(f'/proc/self/ns/{namespace}') != outer, f'shared {namespace} namespace'
    status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    assert int(status['CapEff'].strip(), 16) == 0
    assert int(status['CapPrm'].strip(), 16) == 0
    assert status['NoNewPrivs'].strip() == '1'
    allowed = {'HOME', 'TMPDIR', 'PATH', 'LANG', 'CF_AUDIT_CHDIR', 'PWD', 'SHLVL', '_', 'LC_CTYPE', 'OLDPWD'}
    assert set(os.environ) <= allowed, f'unexpected environment names: {sorted(set(os.environ) - allowed)}'
    # CPython may coerce an unavailable locale in the otherwise empty rootfs.
    assert os.environ.get('LC_CTYPE') in (None, 'C.UTF-8', 'C.utf8', 'C.UTF8')
    assert os.environ.get('OLDPWD') in (None, '/')
    assert os.environ['HOME'] == '/work/.home'
    assert os.environ['TMPDIR'] == '/tmp'
    assert not Path('/var/run/docker.sock').exists()
    for filesystem in ('/', '/dev', '/proc'):
        assert os.statvfs(filesystem).f_flag & os.ST_RDONLY, f'writable mount: {filesystem}'
    protected = ['/target', '/usr', '/etc', '/dev']
    if Path('/dev/shm').is_dir():
        protected.append('/dev/shm')
    for directory in protected:
        try:
            with open(f'{directory}/audit-write-probe', 'x'):
                pass
        except OSError as error:
            assert error.errno in (errno.EROFS, errno.EACCES), (directory, error.errno)
        else:
            raise AssertionError(f'host path was writable: {directory}')
    Path('/work/write-probe').write_text('synthetic scratch state')
    Path('/tmp/write-probe').write_text('synthetic temporary state')
    probe = socket.socket()
    probe.settimeout(1)
    try:
        probe.connect(('198.51.100.1', 443))
    except OSError:
        pass
    else:
        raise AssertionError('external network was reachable')
    finally:
        probe.close()
    assert resource.getrlimit(resource.RLIMIT_AS)[0] <= 1073741824
    assert resource.getrlimit(resource.RLIMIT_NPROC)[0] <= 1024
    assert resource.getrlimit(resource.RLIMIT_FSIZE)[0] <= 67108864
    assert resource.getrlimit(resource.RLIMIT_NOFILE)[0] <= 4096
    assert resource.getrlimit(resource.RLIMIT_CPU)[0] <= 120
    assert os.statvfs('/work').f_blocks * os.statvfs('/work').f_frsize <= 67108864
    assert os.statvfs('/tmp').f_blocks * os.statvfs('/tmp').f_frsize <= 268435456
    print('PASS: isolated network, empty allowlisted environment, read-only host paths, '
          'scratch writes, no Docker socket, and CPU/memory/process/file/disk limits')


if __name__ == '__main__':
    main()
