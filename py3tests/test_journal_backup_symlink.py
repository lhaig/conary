"""JobJournal.backup hard-links the symlink itself, even when it dangles."""
import os

from conary.local import journal


def test_backup_dangling_symlink(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    link = root / 'test'
    os.symlink('foo', str(link))
    j = journal.JobJournal(str(tmp_path / 'journal'), root=str(root) + '/',
                           create=True)
    j.backup(str(link))
    names = sorted(os.listdir(str(root)))
    assert len(names) == 2
    backup = [n for n in names if n != 'test'][0]
    assert os.path.islink(str(root / backup))
    assert os.readlink(str(root / backup)) == 'foo'
