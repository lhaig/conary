"""packagepolicy._runPythonScript output is decoded to str, so
_getPythonSysPath returns str paths and _getPythonVersion a str."""
import subprocess
import sys

from conary.build import packagepolicy


class _Policy:
    """Just the attributes the unbound methods touch."""
    _runPythonScript = packagepolicy._dependency._runPythonScript
    _getPythonVersion = packagepolicy._dependency._getPythonVersion
    _getPythonSysPath = packagepolicy._dependency._getPythonSysPath
    _getPythonVersionFromPath = (
        packagepolicy._dependency._getPythonVersionFromPath)
    bootstrapPythonFlags = None
    bootstrapSysPath = None

    def __init__(self):
        self.pythonVersionCache = {}
        self.messages = []

    def info(self, *args):
        self.messages.append(args)

    warn = info


def _expected(script):
    out = subprocess.run([sys.executable, '-Ec', script], env={},
                         stdout=subprocess.PIPE, check=True).stdout
    return out.decode()


def test_sys_path_is_list_of_str_matching_interpreter():
    pol = _Policy()
    got = pol._getPythonSysPath(sys.executable, '/nonexistent', '/usr/lib')
    want = [x.strip() for x in _expected(
        'import sys;print("\\0".join(sys.path))').split('\0') if x.strip()]
    assert got and all(type(x) is str for x in got)
    assert got == want


def test_version_is_str():
    pol = _Policy()
    ver = pol._getPythonVersion(sys.executable, '/nonexistent', '/usr/lib')
    assert type(ver) is str
    assert ver == '%d.%d' % sys.version_info[:2]
    assert pol.pythonVersionCache[sys.executable] == ver


def test_use_dest_dir(tmp_path):
    pol = _Policy()
    got = pol._getPythonSysPath(sys.executable, str(tmp_path), '/usr/lib',
                                useDestDir=True)
    assert isinstance(got, list)
    assert all(type(x) is str for x in got)
