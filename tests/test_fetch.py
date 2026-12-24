import os, time, unittest, tempfile, shutil, sys
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    HOME=sandbox.name,
    TELEGRAM_USER_ID="42",
    BOT_TOKEN="1:fake",
    ENABLE_MISSAV="false",
    AI_MODEL="",
    TRANSMISSION_URL="",
)
import bot
import core


class Fetch(unittest.TestCase):
    def setUp(self):
        bot.db = {"offset": 0, "picks": {}, "tasks": {}}

    def test_private_only(self):
        with patch.object(bot, "send") as send:
            for uid, chat in [(41, "private"), (42, "group"), (42, "private")]:
                bot.receive(
                    {
                        "from": {"id": uid},
                        "chat": {"id": uid, "type": chat},
                        "text": "/start",
                        "date": int(time.time()),
                    }
                )
            send.assert_called_once()
            self.assertNotIn("番号", str(send.call_args))

    def test_no_secret_in_child(self):
        self.assertFalse(
            set(core.child_env()) & {"BOT_TOKEN", "AI_API_KEY", "TRANSMISSION_PASSWORD"}
        )

    def test_choices(self):
        with patch.object(bot, "ebook", return_value="sent") as submit:
            bot.listing("book", "EPUB", [dict(id="1:abc", name="Test")])
            nonce = bot.db["picks"]["nonce"]
            bot.choose("1", "bad")
            submit.assert_not_called()
            self.assertEqual(bot.choose("1", nonce), "sent")
            bot.choose("1", nonce)
            submit.assert_called_once()

    def test_movie(self):
        rows = [
            dict(en="Dune", year=y, cast="actor", imdb="tt0000001")
            for y in (2021, 1984)
        ]
        with (
            patch.object(bot, "imdb", return_value=rows),
            patch.object(
                bot.tpb, "search_torrents", return_value={"results": []}
            ) as search,
        ):
            bot.chinese_movie("沙丘 4K")
            search.assert_not_called()
            bot.choose("1")
            self.assertEqual(search.call_args.args[0], "Dune 2021")

    def test_disabled(self):
        self.assertIn("未启用", bot.handle("/code ABC-123"))
        self.assertIn("TRANSMISSION_URL", bot.handle("/movie Sample"))
        self.assertEqual(bot.intent("hello")[0], "unknown")

    def test_direct(self):
        with (
            patch.object(bot, "AV", True),
            patch.object(
                bot, "lookup", return_value={"directory": "/Actor", "candidates": []}
            ),
            patch.object(bot, "latest", return_value={"updated": time.time()}),
            patch.object(bot, "Q", Path(sandbox.name)),
        ):
            bot.handle("/code ABC-123")
            self.assertFalse(bot.db["tasks"])
            bot.choose("1")
            self.assertEqual(len(bot.db["tasks"]), 1)
            self.assertEqual(len(list(Path(sandbox.name).glob("*.job"))), 1)

    def test_hls(self):
        import worker

        worker.ROOT = worker.Q = Path(sandbox.name)
        worker.FF = shutil.which("ffmpeg")
        worker.selftest()
