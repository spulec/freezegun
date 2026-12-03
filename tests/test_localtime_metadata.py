import time
import unittest
from unittest.mock import patch

from freezegun import freeze_time
from freezegun.api import real_localtime


class TestLocaltimeMetadata(unittest.TestCase):
    def test_frozen_localtime_timezone_metadata(self) -> None:
        for offset, name in ((0, 'UTC'), (-19800, 'IST'), (28800, 'PST')):
            with self.subTest(offset=offset):
                with patch.object(time, 'timezone', offset):
                    with patch.object(time, 'tzname', (name, name)):
                        with freeze_time('2020-01-15 12:00:00'):
                            result = time.localtime()
                            self.assertEqual(result.tm_gmtoff, -offset)
                            self.assertEqual(result.tm_zone, name)
                            self.assertEqual(result.tm_isdst, -1)
                            self.assertEqual(result.tm_min, 30 if offset == -19800 else 0)

    def test_explicit_timestamp_preserves_real_localtime(self) -> None:
        expected = real_localtime(1579089600)
        with freeze_time('1999-01-01'):
            result = time.localtime(1579089600)
        self.assertEqual(result, expected)
        self.assertEqual(result.tm_gmtoff, expected.tm_gmtoff)
        self.assertEqual(result.tm_zone, expected.tm_zone)


if __name__ == '__main__':
    unittest.main()
