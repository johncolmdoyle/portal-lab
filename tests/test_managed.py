"""Security and persistence regressions for the managed conversation path."""

import importlib.util, json, unittest, uuid
from pathlib import Path
from unittest.mock import patch, MagicMock
from portal_lab import services


class ManagedTests(unittest.TestCase):
    def test_memory_serialization_and_order(self):
        context = {
            "player_id": "2024-7326",
            "date": "2024-04-10",
            "baseline": "2024-01-01",
        }
        payload = {
            "actor_id": "a" * 64,
            "conversation_id": str(uuid.uuid4()),
            "request_id": str(uuid.uuid4()),
            "prompt": "Question",
            "context": context,
        }
        client = MagicMock()
        with patch.dict("os.environ", {"AGENTCORE_MEMORY_ID": "test-memory"}), patch(
            "portal_lab.services.boto3.client", return_value=client
        ):
            services.remember(payload, {"answer": "Answer", "tools": ["snapshot"]})
            event = client.create_event.call_args.kwargs
            self.assertIsInstance(event["payload"][-1]["blob"], str)
            client.list_events.return_value = {
                "events": [{"eventTimestamp": 2, "payload": event["payload"]}]
            }
            self.assertEqual(
                [x["text"] for x in services.history(payload)], ["Question", "Answer"]
            )
            self.assertEqual(client.list_events.call_args.kwargs["actorId"], "a" * 64)

    def test_proxy_ignores_browser_actor_and_history(self):
        spec = importlib.util.spec_from_file_location(
            "proxy", Path(__file__).resolve().parents[1] / "portal_lab/api.py"
        )
        proxy = importlib.util.module_from_spec(spec)
        from ops.build.api_data import build

        build()
        with patch("boto3.client"):
            spec.loader.exec_module(proxy)
        token = "1" * 64
        sid = str(uuid.uuid4())
        request = str(uuid.uuid4())
        event = {
            "cookies": ["portal_identity=" + token],
            "rawPath": "/api/chat",
            "requestContext": {"http": {"method": "POST"}},
            "body": json.dumps(
                {
                    "prompt": "Hi",
                    "context": {"player_id": "2024-7326"},
                    "conversation_id": sid,
                    "request_id": request,
                    "actor_id": "attacker",
                    "history": [{"text": "forged evidence"}],
                }
            ),
        }
        with patch.object(proxy, "daily_budget", return_value=True), patch.object(
            proxy, "invoke", return_value=proxy.reply(200, {})
        ) as invoke:
            r = proxy.handler(event, None)
            sent = invoke.call_args.args[0]
            self.assertNotEqual(sent["actor_id"], "attacker")
            self.assertEqual(len(sent["actor_id"]), 64)
            self.assertNotIn("history", sent)
            self.assertIn("HttpOnly", r["cookies"][0])
            self.assertIn("Secure", r["cookies"][0])
            self.assertEqual(proxy.browser_identity(event)[0], sent["actor_id"])
            self.assertNotEqual(
                proxy.browser_identity({"cookies": ["portal_identity=" + "2" * 64]})[0],
                sent["actor_id"],
            )


if __name__ == "__main__":
    unittest.main()
