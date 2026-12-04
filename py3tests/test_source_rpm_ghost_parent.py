"""addCapsule.doRPM: a %ghost entry that is the parent of other entries.

Fedora's `filesystem` rpm lists /usr/share/locale/agr as a ghost *regular
file* (mode 0100755) and then /usr/share/locale/agr/LC_MESSAGES below it.  The
cook created the ghost placeholder as a file and then failed with
NotADirectoryError creating the entry beneath it.  A ghost that has children
is a directory.
"""
import stat
import types


from conary import rpmhelper
from conary.build import source

GHOST = rpmhelper.RPMFILE_GHOST


class _Recipe:
    def __init__(self, destdir):
        self.macros = types.SimpleNamespace(destdir=destdir)
        self.capsuleFileSha1s = {}
        self.pathData = None
        self.excluded = []

    def ExcludeDirectories(self, exceptions=None):
        self.excluded = exceptions

    def InitialContents(self, paths):
        pass

    Config = MissingOkay = MakeDevices = InitialContents

    def _validatePathInfoForCapsule(self, data, ignore):
        pass

    def _setPathInfoForCapsule(self, f, data, package):
        self.pathData = data

    def _addCapsule(self, *args):
        pass


def _entry(path, mode, flags=0):
    return (path, 'root', 'root', mode, 0, 0, flags, 0, '', '', 0)


def _doRPM(monkeypatch, tmp_path, entries):
    dest = tmp_path / 'dest'
    dest.mkdir()
    monkeypatch.setattr(source, '_extractFilesFromRPM',
                        lambda *a, **k: entries)
    monkeypatch.setattr(source, '_extractScriptsFromRPM', lambda *a: None)
    manifest = types.SimpleNamespace(recordRelativePaths=lambda p: None,
                                     create=lambda: None)
    recipe = _Recipe(str(tmp_path / 'build' / 'dest'))
    fake = types.SimpleNamespace(recipe=recipe, manifest=manifest,
                                 package=None, ignoreConflictingPaths=set(),
                                 capsuleType='rpm')
    source.addCapsule.doRPM(fake, 'x.rpm', str(dest))
    return dest, recipe


def test_ghost_file_with_children_becomes_a_directory(monkeypatch, tmp_path):
    entries = [
        _entry('/usr/share/locale/agr', 0o100755, GHOST),
        _entry('/usr/share/locale/agr/LC_MESSAGES', 0o100755, GHOST),
        _entry('/usr/share/locale/agr_PE', 0o040755),
    ]
    dest, recipe = _doRPM(monkeypatch, tmp_path, entries)
    assert (dest / 'usr/share/locale/agr').is_dir()
    assert (dest / 'usr/share/locale/agr/LC_MESSAGES').is_file()
    modes = {p[0]: stat.S_IFMT(p[3]) for p in recipe.pathData}
    assert modes['/usr/share/locale/agr'] == stat.S_IFDIR
    assert modes['/usr/share/locale/agr/LC_MESSAGES'] == stat.S_IFREG
    assert recipe.excluded.match('/usr/share/locale/agr')


def test_ghost_file_without_children_stays_a_file(monkeypatch, tmp_path):
    entries = [_entry('/var/log/lastlog', 0o100644, GHOST),
               _entry('/var/log', 0o040755)]
    dest, recipe = _doRPM(monkeypatch, tmp_path, entries)
    assert (dest / 'var/log/lastlog').is_file()
    modes = {p[0]: stat.S_IFMT(p[3]) for p in recipe.pathData}
    assert modes['/var/log/lastlog'] == stat.S_IFREG


def test_non_ghost_file_is_not_touched(monkeypatch, tmp_path):
    entries = [_entry('/etc/a', 0o100644)]
    dest, recipe = _doRPM(monkeypatch, tmp_path, entries)
    assert dict((p[0], p[3]) for p in recipe.pathData) == {'/etc/a': 0o100644}
