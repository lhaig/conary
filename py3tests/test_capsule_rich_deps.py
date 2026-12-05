"""rpm rich (boolean) dependencies do not become Conary rpm: requirements.

rpm 4.13+ writes a requirement such as "(libcrypto.so.4()(64bit) or
libcrypto.so.3()(64bit))" or "(grubby > 8.40-72 if grubby)" into REQUIRENAME.
The name starts with "(" (rpmdsIsRich); the header does not set an
RPMSENSE_RICH flag bit (the real header's flags are 0x0 / 0x4000).  Conary's
rpm: class has no disjunction or condition, so the string would become a
literal dependency name no trove can provide.
"""
import pytest

from conary import rpmhelper
from conary.deps import deps


class _Header(rpmhelper._RpmHeader):
    """A header holding only the requirement and provide tags."""

    def __init__(self, entries):
        self._entries = entries

    def get(self, item, default):
        return self._entries.get(item, default)


def _requires(names, flags=None, versions=None):
    flags = flags if flags is not None else [0] * len(names)
    versions = versions if versions is not None else [''] * len(names)
    hdr = _Header({rpmhelper.REQUIRENAME: list(names),
                   rpmhelper.REQUIREFLAGS: list(flags),
                   rpmhelper.REQUIREVERSION: list(versions)})
    return hdr.getRequires()


def _rpm_names(depset):
    return sorted(d.name for d in depset.iterDepsByClass(deps.RpmDependencies))


RICH = [
    '(libcrypto.so.4()(64bit) or libcrypto.so.3()(64bit))',
    '(grubby > 8.40-72 if grubby)',
    '(sdubby > 1.0-3 if sdubby)',
    '(glibc-gconv-extra(aarch-64) = 2.44-2.fc45 if redhat-rpm-config)',
    '(util-linux-core or util-linux)',
    '(foo with bar)',
    '(foo without bar)',
    '(foo and bar)',
    '(foo unless bar)',
    '(foo if bar else baz)',
    '((a or b) and (c if d))',
    '(python3.15dist(urllib3) < 3~~ with python3.15dist(urllib3) >= 1.21.1)',
    '(openssl3-libs if openssl3-libs)',
]


@pytest.mark.parametrize('rich', RICH)
def test_rich_requirement_is_dropped(rich):
    ds = _requires([rich])
    assert str(ds) == '', str(ds)


def test_leading_whitespace_rich_is_dropped():
    assert str(_requires(['  (a or b)'])) == ''


def test_other_requirements_unchanged():
    plain = ['bash', 'libfoo.so.1()(64bit)', 'libbar.so.2(BAR_1)(64bit)',
             'python3.15dist(requests)', 'config(foo)', '/usr/bin/env']
    names = plain[:2] + RICH + plain[2:]
    got = _requires(names)
    want = _requires(plain)
    assert str(got) == str(want)
    assert 'bash' in _rpm_names(got)
    assert any(d.name == '/usr/bin/env'
               for d in got.iterDepsByClass(deps.FileDependencies))
    # nothing of a rich dependency leaks in under any class
    for token in ('if', 'or', 'with', 'unless', 'redhat-rpm-config'):
        assert token not in ' '.join(_rpm_names(got)).split()


def test_rpmlib_rich_feature_stays():
    """The package still requires rpmlib(RichDependencies); that stays in the
    rpmlib: class so the installing rpm is checked for support."""
    ds = _requires(['rpmlib(RichDependencies)', '(a or b)'],
                   flags=[0x1000000, 0])
    assert [d.name for d in ds.iterDepsByClass(deps.RpmLibDependencies)] == [
        'RichDependencies']
    assert _rpm_names(ds) == []


def test_provides_are_not_filtered():
    """Only the requirement side skips rich names; provides are untouched."""
    hdr = _Header({rpmhelper.PROVIDENAME: ['(x or y)', 'plain'],
                   rpmhelper.PROVIDEFLAGS: [0, 0],
                   rpmhelper.PROVIDEVERSION: ['', '']})
    assert _rpm_names(hdr.getProvides()) == ['[x or y]', 'plain']
