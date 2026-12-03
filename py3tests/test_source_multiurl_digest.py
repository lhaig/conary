"""addArchive with a list of URLs names its multiurl:// source by a digest.

The digest is sha1 over the base URLs concatenated in order; it becomes the
multiurl:// source name and the lookaside key, so it must stay byte-for-byte
what Python 2 produced for ASCII URLs.  The literal values below were
computed once from the Py2 algorithm (sha1 of the joined bytes), not with the
production expression.
"""
import pytest

from conary.build import source


class _Recipe:
    """Just the recipe surface Archive.__init__ touches."""

    def __init__(self):
        self.macros = {'host': 'b.example.com'}
        self.multiurlMap = {}
        self.sourceMapped = []

    def sourceMap(self, name):
        self.sourceMapped.append(name)


A = 'http://a.example.com/dir/foo-1.0.tar.gz'
B = 'http://%(host)s/mirror/foo-1.0.tar.gz'
BASE_A = 'http://a.example.com/dir'
BASE_B = 'http://b.example.com/mirror'


@pytest.mark.parametrize('urls, digest, bases', [
    ([A, B], '88d58c3bcfd0fe53b062a643825d31202a854f93', [BASE_A, BASE_B]),
    ([B, A], '4bdb5b1316a7673d322a1e41000cfeae891f3bfd', [BASE_B, BASE_A]),
    # a tuple works like a list
    ((A, B), '88d58c3bcfd0fe53b062a643825d31202a854f93', [BASE_A, BASE_B]),
])
def test_multiurl_digest_and_sourcename(urls, digest, bases):
    recipe = _Recipe()
    arch = source.Archive(recipe, urls)
    assert recipe.multiurlMap == {digest: bases}
    assert arch.sourcename == 'multiurl://%s/foo-1.0.tar.gz' % digest
    assert recipe.sourceMapped == [arch.sourcename]
