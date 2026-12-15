"""Provider contract tests. Neither credentials nor network access are needed."""

import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fastapi import HTTPException
from pydantic import ValidationError

import engine

OPTIONS = [
    {"title": "Morgenlicht", "description": "Licht fällt durch helle Vorhänge."},
    {"title": "Dämmerung", "description": "Der Raum liegt im Halbschatten."},
]
STEP = {"kind": "variants", "prompt": "Wie soll der Raum wirken?", "hint": "", "options": OPTIONS}


def response():
    part = {"type": "output_text", "text": json.dumps({"text": "Entwurf"})}
    return {"status": "completed", "output": [{"type": "message", "content": [part]}]}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.env = {"OPENAI_API_KEY": "test-key", "DKHUB_OPENAI_MODEL": "test-model"}
        self.enterContext(patch("engine.os", SimpleNamespace(environ=self.env)))
        self.read = self.enterContext(patch.object(Path, "read_text", autospec=True, side_effect=FileNotFoundError))
        self.opener = self.enterContext(patch("engine.build_opener"))
        self.open = self.opener.return_value.open
        self.open.side_effect = lambda *args, **kwargs: io.BytesIO(json.dumps(response()).encode())

    def expect_failure(self, status):
        with self.assertRaises(HTTPException) as exc:
            engine.assist("summary", {})
        self.assertEqual(exc.exception.status_code, status)
        self.assertNotIn("test-key", exc.exception.detail)

    def test_dkhub_settings_and_deactivation(self):
        self.env["DKHUB_SETTINGS_FILE"] = "hub.json"
        self.read.side_effect = None
        settings = {"enabled": True, "openai_key": "hub-key", "openai_model": "hub-model"}
        self.read.return_value = json.dumps(settings)
        self.assertTrue(engine.available())
        engine.assist("structure", {})
        self.assertEqual(self.read.call_args.args[0], Path("hub.json"))
        request = self.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer hub-key")
        self.assertEqual(json.loads(request.data)["model"], "hub-model")
        self.env["DKHUB_AI_ENABLED"] = "0"
        self.assertFalse(engine.available())
        del self.env["DKHUB_AI_ENABLED"]
        self.read.return_value = json.dumps({**settings, "enabled": False})
        self.expect_failure(503)
        self.open.assert_called_once()

    def test_explicit_missing_or_invalid_file_does_not_fall_back_to_env(self):
        self.env["DKHUB_SETTINGS_FILE"] = "missing.json"
        self.expect_failure(503)
        self.read.side_effect = None
        for value in ("invalid", "null", "[]", "{}", '{"enabled":true,"openai_key":3}'):
            with self.subTest(value=value):
                self.read.return_value = value
                self.assertFalse(engine.available())
                self.expect_failure(503)
        self.open.assert_not_called()

    def test_shared_memory_file_or_environment(self):
        self.env.clear()
        self.assertFalse(engine.available())
        self.expect_failure(503)
        self.env["OPENAI_API_KEY"] = "test-key"
        self.assertTrue(engine.available())
        self.read.side_effect = None
        self.read.return_value = json.dumps({"enabled": True, "openai_key": "temporary"})
        engine.assist("technical", {})
        self.assertEqual(self.read.call_args.args[0], Path("/dev/shm/dkstudio-ai.json"))
        self.assertEqual(self.open.call_args.args[0].get_header("Authorization"), "Bearer temporary")

    def test_each_tool_requests_one_structured_draft(self):
        context = {"original": {"title": "Leseplatz"}, "decisions": ["Ruhe", "Holz"]}
        instructions = set()
        for tool in engine.TASKS:
            result = engine.assist(tool, context)
            self.assertEqual(result, "Entwurf")
            request = self.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
            self.assertIsNone(self.opener.call_args.args[0].redirect_request())
            body = json.loads(request.data)
            self.assertNotIn("test-key", str(body))
            self.assertEqual(body["model"], "test-model")
            self.assertFalse(body["store"])
            self.assertEqual(json.loads(body["input"]), context)
            fmt = body["text"]["format"]
            self.assertEqual(fmt["type"], "json_schema")
            self.assertTrue(fmt["strict"])
            self.assertEqual(fmt["schema"]["required"], ["text"])
            self.assertFalse(fmt["schema"]["additionalProperties"])
            self.assertEqual(list(fmt["schema"]["properties"]), ["text"])
            instructions.add(body["instructions"])
        self.assertEqual(len(instructions), 5)

    def test_allowed_step_forms(self):
        for kind in ("question", "free_text", "summary", "single", "multiple", "variants"):
            options = [] if kind in ("question", "free_text", "summary") else OPTIONS
            engine.Step.model_validate({**STEP, "kind": kind, "options": options})
            with self.assertRaises(ValidationError):
                engine.Step.model_validate({**STEP, "kind": kind, "options": OPTIONS[:1]})

    def test_invalid_or_unfinished_output_cannot_be_used(self):
        for text in ('{}', '{"text":" "}', '{"text":"a","step":{}}', json.dumps({"text":"a"*6001})):
            payload = response()
            payload["output"][0]["content"][0]["text"] = text
            with self.subTest(payload=payload):
                self.open.side_effect = None
                self.open.return_value = io.BytesIO(json.dumps(payload).encode())
                self.expect_failure(502)
        self.open.return_value = io.BytesIO(json.dumps(response()).encode() + b" " * engine.LIMIT)
        self.expect_failure(502)

    def test_provider_errors_are_redacted_and_lock_is_released(self):
        for error, status in (
            (HTTPError("test", 429, "test-key", {}, None), 429),
            (HTTPError("test", 401, "test-key", {}, None), 502),
            (URLError("test-key"), 502), (TimeoutError(), 504), (URLError(TimeoutError()), 504),
        ):
            with self.subTest(error=type(error)):
                self.open.side_effect = error
                self.expect_failure(status)
        with engine.AI_LOCK:
            self.expect_failure(429)
        self.open.side_effect = None
        self.open.return_value = io.BytesIO(json.dumps(response()).encode())
        self.assertEqual(engine.assist("structure", {}), "Entwurf")
