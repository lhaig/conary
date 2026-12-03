import os
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_ccs2tar_writes_binary_tar_to_stdout():
    env = dict(os.environ, PYTHONPATH=ROOT)
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, 'scripts', 'ccs2tar'),
         os.path.join(ROOT, 'conary_test', 'archive', 'tartest.ccs')],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        stdin=subprocess.DEVNULL, timeout=120)
    assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
    # tar end-of-archive padding must be present and binary clean
    assert proc.stdout.endswith(b'\0' * 1024)
    import io
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode='r|') as tf:
        assert [m.name for m in tf] == ['dummy']
