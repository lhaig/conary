#
# Copyright (c) SAS Institute Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#


"""The pgpool driver (POSTGRESQL_POOL) is not supported on Python 3.

The module stays importable so that dbstore's POSTGRESQL_POOL redirect gives
an explicit error instead of the variable being silently ignored.
"""

from . import sqlerrors
from .postgresql_drv import Cursor as PgCursor
from .postgresql_drv import Database as PgDatabase


class Cursor(PgCursor):
    driver = "pgpool"


class Database(PgDatabase):
    driver = "pgpool"
    poolmode = True
    cursorClass = Cursor

    def connect(self, **kw):
        raise sqlerrors.InvalidBackend(
            "the pgpool driver (POSTGRESQL_POOL) is not supported on "
            "Python 3; unset POSTGRESQL_POOL")
