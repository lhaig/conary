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


"""The 'postgresql' dbstore driver.

This is the psycopg2 implementation under the driver name 'postgresql'.
The old pgsql-based driver is gone (the module is dead); callers such as
conary.server.migrate and the test harness key on driver == 'postgresql',
so the subclasses rename the driver instead of aliasing psycopg2_drv.
"""

from . import psycopg2_drv


class Cursor(psycopg2_drv.Cursor):
    driver = "postgresql"


class Database(psycopg2_drv.Database):
    driver = "postgresql"
    cursorClass = Cursor
