from unittest.mock import patch
import unittest
import sys
from pathlib import Path
import os, tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
tmp = tempfile.TemporaryDirectory()
os.environ.update(
    HOME=tmp.name,
    TELEGRAM_USER_ID="42",
    BOT_TOKEN="1:fake",
    ENABLE_MISSAV="false",
    AI_MODEL="",
    TRANSMISSION_URL="",
)
import agents
import bot


class Switching(unittest.TestCase):
    def setUp(self):
        profiles = agents.configured(
            dict(
                AI_BASE_URL="https://one.invalid/v1",
                AI_MODEL="first",
                AI_API_KEY="private-one",
                AI_2_BASE_URL="https://two.invalid/v1/",
                AI_2_MODEL="second",
                AI_2_PROTOCOL="anthropic",
                AI_2_API_KEY="private-two",
            )
        )
        for name, value in [
            ("AGENTS", profiles),
            ("db", {"picks": {"nonce": "a"}, "tasks": {}}),
            ("DB", Path(tmp.name) / "test.json"),
        ]:
            p = patch.object(bot, name, value)
            p.start()
            self.addCleanup(p.stop)

    @patch("agents.httpx.post")
    def test_providers(self, post):
        content = '{"kind":"book","query":"sample","action":"search"}'
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": content}}]
        }
        self.assertEqual(bot.ai("sample")[0], "book")
        self.assertEqual(
            post.call_args.args[0], "https://one.invalid/v1/chat/completions"
        )
        self.assertEqual(
            post.call_args.kwargs["headers"], {"Authorization": "Bearer private-one"}
        )
        menu = bot.dispatch("/agent 2")
        self.assertNotIn("private-", str(menu))
        self.assertEqual(bot.load(bot.DB, {})["agent"], "2")
        self.assertNotIn("private-", bot.DB.read_text())
        self.assertEqual(bot.db["picks"]["nonce"], "a")
        post.return_value.json.return_value = {
            "content": [{"type": "text", "text": content}]
        }
        self.assertEqual(bot.ai("sample")[0], "book")
        self.assertEqual(post.call_args.args[0], "https://two.invalid/v1/messages")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])
        self.assertEqual(post.call_args.kwargs["headers"]["x-api-key"], "private-two")
        post.return_value.json.return_value = {
            "content": [{"type": "text", "text": '["tt2"]'}]
        }
        self.assertEqual(
            bot.identify(
                "片名",
                [
                    dict(en="A", year=2001, imdb="tt1"),
                    dict(en="B", year=2002, imdb="tt2"),
                ],
            )[0]["imdb"],
            "tt2",
        )
        self.assertEqual(post.call_args.kwargs["json"]["model"], "second")

    @patch("agents.httpx.post")
    def test_no_forwarding(self, post):
        bot.dispatch("/agent https://other.invalid")
        self.assertEqual(bot.active_agent().model, "first")
        bot.dispatch("/agent off")
        self.assertEqual(bot.intent("sample")[0], "unknown")
        bot.db["agent"] = "9"
        self.assertIsNone(bot.active_agent())
        post.assert_not_called()

    @patch("bot.tg")
    def test_owner_only(self, tg):
        c = dict(
            id="0", data="agent:2", message={"chat": {"type": "private", "id": 42}}
        )
        bot.callback({**c, "from": {"id": 43}})
        tg.assert_not_called()
        bot.callback({**c, "from": {"id": 42}})
        self.assertEqual(bot.active_agent().model, "second")

    def test_no_inherited_key(self):
        p = agents.configured(
            dict(
                AI_API_KEY="private",
                AI_2_BASE_URL="http://local:1234/v1",
                AI_2_MODEL="local",
            )
        )
        self.assertEqual(p["2"].key, "")
