"""checkin turns OS errors from fetching sources into CvcError.

Py2 kept IOError and OSError apart, so IOError('failed to extract source ...')
from the RPM code propagated to the caller.  On Py3 it is an OSError with
errno None; it must not become CvcError('Error accessing source file None').
"""
import errno

import pytest

from conary import checkin, errors


@pytest.mark.parametrize('exc, message', [
    (FileNotFoundError(errno.ENOENT, 'No such file', '/x/foo.tar'),
     'Source file /x/foo.tar does not exist'),
    (PermissionError(errno.EACCES, 'Permission denied', '/x/foo.tar'),
     'Error accessing source file /x/foo.tar: Permission denied'),
])
def test_os_errors_become_cvc_errors(exc, message):
    err = checkin._sourceOSErrorToCvcError(exc)
    assert isinstance(err, errors.CvcError)
    assert str(err) == message


def test_error_without_errno_propagates():
    assert checkin._sourceOSErrorToCvcError(
        IOError('failed to extract source baz from RPM foo.src.rpm')) is None
