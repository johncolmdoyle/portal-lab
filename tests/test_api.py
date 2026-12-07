"""Exercise the public API contract without credentials or network calls.

The Lambda event is the trust boundary: browser payloads must not select an actor,
forge successful analyst counters, or bypass validation before Runtime invocation.
"""

import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
import uuid
from unittest.mock import MagicMock, patch
from ops.build.api_data import build


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()
        spec = importlib.util.spec_from_file_location(
            "api_under_test", Path(__file__).resolve().parents[1] / "portal_lab/api.py"
        )
        cls.api = importlib.util.module_from_spec(spec)
        with patch("boto3.client"):
            spec.loader.exec_module(cls.api)

    def event(self, body=None, path="/api/chat", method="POST"):
        if body is None:
            body = {
                "prompt": "Explain his ranking",
                "context": {"player_id": "2024-7326", "date": "2024-04-10"},
                "conversation_id": str(uuid.uuid4()),
                "request_id": str(uuid.uuid4()),
            }
        return {
            "rawPath": path,
            "headers": {"origin": self.api.DOMAIN},
            "cookies": ["portal_identity=" + "1" * 64],
            "requestContext": {"http": {"method": method}},
            "body": json.dumps(body),
        }

    def test_foreign_origin_never_invokes_runtime(self):
        event = self.event()
        event["headers"]["origin"] = "https://untrusted.example"
        with patch.object(self.api, "invoke") as invoke:
            self.assertEqual(self.api.handle(event, None, "a" * 64)["statusCode"], 403)
        invoke.assert_not_called()

    def test_bad_body_and_oversized_payload_never_invoke_runtime(self):
        for raw, status in [("not JSON", 400), ("[]", 400), ("x" * 120001, 413)]:
            with self.subTest(raw_length=len(raw)), patch.object(
                self.api, "invoke"
            ) as invoke:
                event = self.event()
                event["body"] = raw
                self.assertEqual(
                    self.api.handle(event, None, "a" * 64)["statusCode"], status
                )
                invoke.assert_not_called()

    def test_budget_exhaustion_returns_429_without_model_call(self):
        with patch.object(self.api, "daily_budget", return_value=False), patch.object(
            self.api, "invoke"
        ) as invoke:
            self.assertEqual(
                self.api.handle(self.event(), None, "a" * 64)["statusCode"], 429
            )
            invoke.assert_not_called()

    def test_base64_function_url_body_is_decoded(self):
        event = self.event()
        event["body"] = base64.b64encode(event["body"].encode()).decode()
        event["isBase64Encoded"] = True
        with patch.object(self.api, "daily_budget", return_value=True), patch.object(
            self.api, "invoke", return_value=self.api.reply(200, {"answer": "ok"})
        ) as invoke:
            self.assertEqual(self.api.handle(event, None, "a" * 64)["statusCode"], 200)
            self.assertEqual(invoke.call_args.args[0]["prompt"], "Explain his ranking")

    def test_client_cannot_forge_server_side_success_metrics(self):
        with patch.object(self.api, "record") as record:
            response = self.api.handle(
                self.event({"event": "analyst_answers"}, "/api/analytics"),
                None,
                "a" * 64,
            )
            self.assertEqual(response["statusCode"], 400)
            record.assert_not_called()

    def test_success_and_failure_are_counted_separately(self):
        for status, body, metric in [
            (200, {"answer": "Verified"}, "analyst_answers"),
            (502, {"detail": "Unavailable"}, "analyst_failures"),
        ]:
            with self.subTest(status=status), patch.object(
                self.api, "handle", return_value=self.api.reply(status, body)
            ), patch.object(self.api, "record") as record:
                response = self.api.handler(self.event(), None)
                self.assertEqual(
                    [c.args[1] for c in record.call_args_list],
                    ["analyst_requests", metric],
                )
                self.assertIn("HttpOnly", response["cookies"][0])

    def test_runtime_errors_are_redacted(self):
        with patch.object(self.api, "daily_budget", return_value=True), patch.object(
            self.api, "invoke", side_effect=RuntimeError("secret upstream detail")
        ), patch("builtins.print") as log:
            response = self.api.handle(self.event(), None, "a" * 64)
            self.assertEqual(response["statusCode"], 502)
            self.assertNotIn("secret upstream detail", response["body"])
            self.assertNotIn("secret upstream detail", str(log.call_args))

    def test_conversation_history_uses_cookie_identity(self):
        sid = str(uuid.uuid4())
        event = self.event(path="/api/conversation", method="GET")
        event["queryStringParameters"] = {"session_id": sid, "actor_id": "attacker"}
        with patch.object(
            self.api, "invoke", return_value=self.api.reply(200, {})
        ) as invoke:
            self.api.handler(event, None)
            self.assertEqual(
                invoke.call_args.args[0]["actor_id"],
                self.api.browser_identity(event)[0],
            )
            self.assertEqual(invoke.call_args.args[0]["conversation_id"], sid)

    def test_malformed_cookie_gets_replaced(self):
        actor, cookie = self.api.browser_identity(
            {"cookies": ["portal_identity=attacker"]}
        )
        self.assertEqual(len(actor), 64)
        self.assertNotIn("attacker", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_execution_sessions_are_scoped_to_actor_conversation_and_version(self):
        client = MagicMock()
        client.invoke_agent_runtime.side_effect = lambda **kwargs: {
            "response": io.BytesIO(b'{"answer":"ok"}')
        }
        with patch.object(self.api, "client", client), patch.dict(
            os.environ, {"AGENTCORE_RUNTIME_ARN": "test"}
        ):
            for actor, conversation, version in [
                ("a", "one", "v1"),
                ("a", "one", "v1"),
                ("b", "one", "v1"),
                ("a", "two", "v1"),
                ("a", "one", "v2"),
            ]:
                with patch.object(self.api, "RUNTIME_VERSION", version):
                    self.api.invoke(
                        {"actor_id": actor, "conversation_id": conversation}
                    )
        sessions = [
            c.kwargs["runtimeSessionId"]
            for c in client.invoke_agent_runtime.call_args_list
        ]
        self.assertEqual(sessions[0], sessions[1])
        self.assertEqual(len(set(sessions)), 4)
