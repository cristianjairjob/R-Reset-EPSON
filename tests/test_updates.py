import unittest
from unittest.mock import patch, MagicMock
import updates

class UpdateTests(unittest.TestCase):
    def test_versions(self):
        for tag in ("v1.6.2", "v1.6.1", "v1.7.0-rc1", "invalid"):
            self.assertIsNone(updates.newer_release({"tag_name": tag}))
        self.assertEqual(updates.newer_release({"tag_name": "v1.10.0", "html_url": "https://evil.invalid"}),
                         ("1.10.0", updates.RELEASES + "v1.10.0"))
        self.assertIsNone(updates.newer_release({"tag_name": "v2.0.0"}, current=(2,0,0)))
        for flag in ("draft", "prerelease"):
            self.assertIsNone(updates.newer_release({"tag_name": "v2.0.0", flag: True}))

    @patch("updates.urlopen", side_effect=TimeoutError)
    def test_offline(self, mock):
        self.assertIsNone(updates.check_latest())
        self.assertEqual(mock.call_args.kwargs["timeout"], 4)

    @patch("updates.urlopen")
    def test_response(self, mock):
        response = mock.return_value.__enter__.return_value
        response.read.return_value = b'{"tag_name":"v2.0.0"}'
        self.assertEqual(updates.check_latest(), ("2.0.0", updates.RELEASES+"v2.0.0"))
        response.read.return_value = b'invalid'
        self.assertIsNone(updates.check_latest())
        response.read.return_value = b'x' * 262145
        self.assertIsNone(updates.check_latest())
