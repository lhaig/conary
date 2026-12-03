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


from testrunner import testhelp

class MockTest(testhelp.TestCase):
    # Tests that self.mock() does the right thing
    # If it doesn't, either test1 or test2 will fail
    def test1(self):
        fakever = "9.99"
        import sys

        self.assertFalse(sys.version == fakever)
        self.mock(sys, "version", fakever)
        self.assertEqual(sys.version, fakever)

        self.assertFalse(hasattr(sys, 'blah'))
        self.mock(sys, "blah", 100)
        self.assertEqual(sys.blah, 100)

        self.assertFalse(hasattr(self, 'goo'))
        self.mock(self, "goo", lambda x: x + 1)
        self.assertEqual(self.goo(1), 2)

    test2 = test1

    class BaseClass1(object):
        foo = 'A'

    class ChildClass1(BaseClass1):
        pass

    class BaseClass2:
        foo = 'A'

    class ChildClass2(BaseClass2):
        foo = 'A'

    def test3(self):
        # Make sure if an attribute came in through inheritance that we're
        # restoring it corectly in child classes (BaseClass1, ChildClass1)
        # BaseClass2 and ChildClass2 make sure old-style classes work too
        # (and we don't mistakenly interpret two equal values as the same,
        # inadvertently removing the object in ChildClass2)
        self.assertEqual(self.BaseClass1.foo, "A")
        self.assertEqual(self.ChildClass1.foo, "A")
        self.assertEqual(self.BaseClass2.foo, "A")
        self.assertEqual(self.ChildClass2.foo, "A")

        self.BaseClass1.foo = 'AA'
        self.assertEqual(self.ChildClass1.foo, "AA")
        self.BaseClass1.foo = 'A'

        self.BaseClass2.foo = 'AA'
        self.assertEqual(self.ChildClass2.foo, "A")
        self.BaseClass2.foo = 'A'

        self.mock(self.ChildClass1, 'foo', 'B')
        c = self.ChildClass1()
        self.assertEqual(c.foo, "B")

        self.mock(self.ChildClass2, 'foo', 'B')
        c = self.ChildClass2()
        self.assertEqual(c.foo, "B")

        self.mock(self.BaseClass2, 'foo', 'BB')
        c = self.BaseClass2()
        self.assertEqual(c.foo, "BB")

    test4 = test3

    class BaseClassStatic1(object):
        @staticmethod
        def foo():
            return 1

    def testStaticMethods1(self):
        self.assertEqual(self.BaseClassStatic1.foo(), 1)
        self.assertEqual(self.BaseClassStatic1().foo(), 1)

        def mockFoo():
            return 2

        self.mock(self.BaseClassStatic1, 'foo', mockFoo)
        self.assertEqual(self.BaseClassStatic1.foo(), 2)
        self.assertEqual(self.BaseClassStatic1().foo(), 2)

    testStaticMethods2 = testStaticMethods1

    class BaseClassMethod1(object):
        @classmethod
        def foo(cls):
            return 1

    def testClassMethods1(self):
        self.assertEqual(self.BaseClassMethod1.foo(), 1)
        self.assertEqual(self.BaseClassMethod1().foo(), 1)

        def mockFoo(cls):
            return 2

        self.mock(self.BaseClassMethod1, 'foo', mockFoo)
        self.assertEqual(self.BaseClassMethod1.foo(), 2)
        self.assertEqual(self.BaseClassMethod1().foo(), 2)

    testClassMethods2 = testClassMethods1


class CaptureOutputTest(testhelp.TestCase):
    # captureOutput must see conary log output (the conary log handler holds
    # sys.stderr from import time) and must put the handler back afterwards.

    def _handlerStream(self):
        from conary.lib import log
        return log.hdlr.stream

    def testCapturesLogStreams(self):
        import sys
        from conary.lib import log
        def emit():
            log.warning('careful')
            print('out')
            print('err', file=sys.stderr)
            log.error('broken')
        log.resetErrorOccurred()
        try:
            _, text = self.captureOutput(emit)
        finally:
            log.resetErrorOccurred()
        self.assertEqual(
            text, 'warning: careful\nout\nerr\nerror: broken\n')

    def testCapturesLogInfoAtLogLevel(self):
        import logging
        from conary.lib import log
        _, text = self.captureOutput(
            lambda: log.info('detail'), logLevel=logging.INFO)
        self.assertEqual(text, '+ detail\n')

    def testRestoresStreams(self):
        import sys
        from conary.lib import log
        before = (self._handlerStream(), sys.stdout, sys.stderr)
        self.captureOutput(lambda: log.warning('x'))
        self.assertIs(self._handlerStream(), before[0])
        self.assertIs(sys.stdout, before[1])
        self.assertIs(sys.stderr, before[2])

    def testRestoresStreamsOnException(self):
        import sys
        before = (self._handlerStream(), sys.stdout, sys.stderr)
        def boom():
            raise RuntimeError('boom')
        self.assertRaises(RuntimeError, self.captureOutput, boom)
        self.assertIs(self._handlerStream(), before[0])
        self.assertIs(sys.stdout, before[1])
        self.assertIs(sys.stderr, before[2])
        err, text = self.captureOutput(boom, _returnException=True)
        self.assertIsInstance(err, RuntimeError)
        self.assertIs(self._handlerStream(), before[0])
        self.assertIs(sys.stderr, before[2])

    def testFd2Captured(self):
        import os
        _, text = self.captureOutput(lambda: os.write(2, b'raw\n'))
        self.assertEqual(text, 'raw\n')

    def testLogLevelReachesFunctionThatTakesIt(self):
        # buildRecipe(logLevel=...) sets the verbosity itself; the caller's
        # level has to be passed on, not applied before the call
        import logging
        from conary.lib import log
        seen = []

        def takesLevel(logLevel=logging.WARNING):
            seen.append(logLevel)
            log.setVerbosity(logLevel)
            log.info('inside')

        _, text = self.captureOutput(takesLevel, logLevel=logging.INFO)
        self.assertEqual(seen, [logging.INFO])
        self.assertEqual(text, '+ inside\n')

    def testLogLevelAppliedWhenFunctionDoesNotTakeIt(self):
        import logging
        from conary.lib import log
        seen = []

        def plain():
            seen.append(log.getVerbosity())

        before = log.getVerbosity()
        self.captureOutput(plain, logLevel=logging.INFO)
        self.assertEqual(seen, [logging.INFO])
        self.assertEqual(log.getVerbosity(), before)


class LogFilterContractTest(testhelp.TestCase):
    # Pins the LogFilter contract (see the LogFilter docstring).  Messages go
    # through conary.lib.log so the real filter() path is exercised.

    def setUp(self):
        testhelp.TestCase.setUp(self)
        import logging
        from conary.lib import log
        self._oldLevel = log.getVerbosity()
        log.setVerbosity(logging.INFO)
        self.addCleanup(log.setVerbosity, self._oldLevel)
        self.addCleanup(self.logFilter.clear)

    def testCompareClearsRecords(self):
        # cooktest.py MultipleMainPackageTest.testPrep shape
        from conary.lib import log
        self.logFilter.add()
        log.warning('first')
        self.logFilter.compare(['warning: first'])
        log.error('second')
        self.logFilter.compare(['error: second'])
        self.assertEqual(self.logFilter.records, [])

    def testFailedCompareKeepsRecords(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('first')
        self.assertRaises(AssertionError, self.logFilter.compare, [])
        self.assertEqual(self.logFilter.records, ['warning: first'])

    def testAddKeepsRecords(self):
        # ConfigTest3 in packagepolicytest.py: records accumulate over
        # add/remove cycles until compare() or clear()
        from conary.lib import log
        self.logFilter.add()
        log.warning('one')
        self.logFilter.remove()
        self.assertEqual(self.logFilter.records[0], 'warning: one')
        self.logFilter.add()
        log.warning('two')
        self.logFilter.remove()
        self.logFilter.compare(['warning: one', 'warning: two'])

    def testCompareIsUnordered(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('a')
        log.warning('b')
        self.logFilter.remove()
        self.logFilter.compare(['warning: b', 'warning: a'])

    def testCompareCountsMatter(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('a')
        log.warning('a')
        self.logFilter.remove()
        self.assertRaises(AssertionError, self.logFilter.compare,
                          ['warning: a'])
        self.assertRaises(AssertionError, self.logFilter.compare,
                          ['warning: a', 'warning: a', 'warning: a'])
        self.assertRaises(AssertionError, self.logFilter.compare,
                          ['warning: a', 'warning: b'])
        self.logFilter.compare(['warning: a', 'warning: a'])

    def testAllowMissing(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('a')
        log.warning('extra')
        self.logFilter.remove()
        self.assertRaises(AssertionError, self.logFilter.compare,
                          ['warning: a', 'warning: nope'], allowMissing=True)
        self.logFilter.compare(['warning: a'], allowMissing=True)
        self.assertEqual(self.logFilter.records, [])

    def testIgnoreBeforeAddSurvivesAddAndClearDropsIt(self):
        from conary.lib import log
        self.logFilter.ignore('warning: noisy.*')
        self.logFilter.add()
        log.warning('noisy thing')
        log.warning('real')
        self.logFilter.remove()
        self.assertEqual(self.logFilter.records, ['warning: real'])
        self.logFilter.compare(['warning: real'])
        self.logFilter.clear()
        self.logFilter.add()
        log.warning('noisy thing')
        self.logFilter.remove()
        self.logFilter.compare(['warning: noisy thing'])

    def testStrIsOneRecord(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('line1\nline2')
        self.logFilter.remove()
        self.logFilter.compare('warning: line1\nline2')
        self.logFilter.compare([])
        self.assertRaises(AssertionError, self.logFilter.compare, 'warning: x')

    def testEmptyCompare(self):
        self.logFilter.compare([])
        self.logFilter.compare('')
        self.assertRaises(AssertionError, self.logFilter.compare, ['x'])

    def testDebugAndInfoCaptured(self):
        from conary.lib import log
        self.logFilter.add()
        log.info('detail')
        self.logFilter.remove()
        self.logFilter.compare(['+ detail'])

    def testRegexpCompareUnorderedAndClears(self):
        from conary.lib import log
        self.logFilter.add()
        log.warning('a 1')
        log.warning('b 2')
        self.logFilter.remove()
        self.assertRaises(AssertionError, self.logFilter.regexpCompare,
                          ['warning: a .*', 'warning: c .*'])
        self.logFilter.regexpCompare(['warning: b \\d', 'warning: a .*'])
        self.assertEqual(self.logFilter.records, [])

    def testLogCheckUnordered(self):
        from conary.lib import log

        def emit():
            log.warning('a')
            log.warning('b')
        self.logCheck(emit, (), ['warning: b', 'warning: a'])
        self.logCheck(emit, (), ['warning: b', 'warning: a'])
        self.logCheck(emit, (), ['warning: .', 'warning: .'], regExp=True)
