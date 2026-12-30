import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import book_client as bc


def reply(data=None, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(data).encode(), b"")


def entry(url):
    return dict(domain=url, status="healthy", http_status=200,
                final_url=url + "/eapi/info/domains")


class Failover(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ZLIB_DOMAIN=bc.ORIGINS[-1],
                                     ZLIB_AUTO_FAILOVER="true"))
        self.enterContext(patch.object(bc, "_cached", None))
        self.enterContext(patch.object(bc, "_until", 0))
        self.proc = self.enterContext(patch("book_client.subprocess.run"))
        self.log = Mock()
        self.doctor = reply([entry(url) for url in bc.ORIGINS])

    def search(self):
        return bc.execute("search", "test", log=self.log)

    def test_switch_and_expiry(self):
        self.proc.side_effect = [reply(code=4), self.doctor, reply([]), reply([]), reply([])]
        self.search()
        self.search()
        with patch("book_client.time.monotonic", return_value=bc._until + 1):
            self.search()
        domains = [c.kwargs["env"]["ZLIB_DOMAIN"] for c in self.proc.call_args_list]
        self.assertEqual(domains[2:], [bc.ORIGINS[0], bc.ORIGINS[0], bc.ORIGINS[-1]])

    def test_reject_redirect_and_unknown(self):
        item = entry(bc.ORIGINS[0])
        item["final_url"] = "https://invalid.example/"
        self.proc.side_effect = [reply(code=4), reply([item, entry("https://invalid.example")])]
        with self.assertRaises(bc.Offline):
            self.search()
        self.assertEqual(self.proc.call_count, 2)

    def test_auth_and_empty_results(self):
        self.proc.side_effect = [reply(code=3), reply({"books": []})]
        with self.assertRaises(bc.BookError):
            self.search()
        self.assertEqual(self.search(), {"books": []})
        self.assertEqual(self.proc.call_count, 2)

    def test_disable_and_private(self):
        self.proc.return_value = reply(code=4)
        for config in (dict(ZLIB_AUTO_FAILOVER="false"), dict(ZLIB_DOMAIN="https://private.example")):
            with patch.dict(os.environ, config), self.assertRaises(bc.Offline):
                self.search()
        self.assertEqual(self.proc.call_count, 2)

    def test_timeout_bounded(self):
        self.proc.side_effect = [subprocess.TimeoutExpired("zlib", 20), self.doctor,
                                 reply(code=4), reply(code=4)]
        with self.assertRaises(bc.Offline):
            self.search()
        self.assertEqual(self.proc.call_count, 4)

    def test_download_only_once(self):
        self.proc.side_effect = [reply(code=4), self.doctor, reply({}), reply(code=4)]
        with self.assertRaisesRegex(bc.BookError, "未重复提交"):
            bc.execute("download", "test", log=self.log)
        self.assertEqual([c.args[0][1] for c in self.proc.call_args_list],
                         ["profile", "doctor", "profile", "download"])
        self.assertEqual(self.proc.call_args.kwargs["env"]["ZLIB_DOMAIN"], bc.ORIGINS[0])
