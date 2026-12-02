"""ExcludeDirectories removes an empty root:root 0755 directory from the
package and keeps one owned by a non-root user or group.  The owner and
group are TextStream values; the check compares their str value, not the
frozen bytes."""
import os
import types

import pytest

from conary import files
from conary.build import packagepolicy


class _Pkg:
    def __init__(self):
        self.pathMap = {}
        self.deleted = []

    def delFile(self, path):
        self.deleted.append(path)


def _run(tmp_path, owner, group):
    d = files.Directory(b'\0' * 16, None)
    d.inode.owner.set(owner)
    d.inode.group.set(group)
    (tmp_path / 'emptydir').mkdir()
    os.chmod(tmp_path / 'emptydir', 0o755)
    pkg = _Pkg()
    pkg.pathMap['/emptydir'] = d
    recipe = types.SimpleNamespace(
        macros=types.SimpleNamespace(destdir=str(tmp_path)),
        autopkg=pkg,
        _getCapsulePathsForFile=lambda path: False)
    p = packagepolicy.ExcludeDirectories.__new__(
        packagepolicy.ExcludeDirectories)
    p.recipe = recipe
    p.info = lambda *a, **k: None
    p.doFile('/emptydir')
    return pkg, tmp_path / 'emptydir'


@pytest.mark.parametrize('owner,group,excluded', [
    ('root', 'root', True),
    ('builder', 'root', False),
    ('root', 'builder', False),
    ('builder', 'builder', False),
])
def test_empty_directory_exclusion_by_owner(tmp_path, owner, group, excluded):
    pkg, path = _run(tmp_path, owner, group)
    if excluded:
        assert not path.exists()
        assert pkg.deleted == ['/emptydir']
    else:
        assert path.exists()
        assert pkg.deleted == []
