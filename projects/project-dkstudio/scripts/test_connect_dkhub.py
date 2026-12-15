"""Verify the opt-in helper without touching DKHub settings or running Docker."""

import io
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import connect_dkhub as helper

PROJECT = "a" * 32
CID = "b" * 64
SERVICE = f"dkhub-{PROJECT}"
IMAGE = f"dkforge/project-{PROJECT}:v1"
ROOT = Path("hub/forge/projects/studio")
PIPE = "npipe:////./pipe/dockerDesktopLinuxEngine"
IDENTITY = f"{CID} /{SERVICE} {IMAGE} {PROJECT} managed true"


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.marker = PROJECT + ":2"
        self.settings = {"enabled": True, "openai_model": "local-model", "openai_key": "test-key"}
        self.env = {}
        self.messages = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.enterContext(patch.object(helper, "PROJECT", ROOT))
        self.enterContext(patch.object(helper, "os", SimpleNamespace(environ=self.env)))
        self.read = self.enterContext(patch.object(Path, "read_text", autospec=True, side_effect=self.read_file))
        self.run = self.enterContext(patch.object(subprocess, "run"))
        self.outputs()

    def read_file(self, path, **kwargs):
        if path.name == ".dkforge-project":
            return self.marker
        return json.dumps({**self.settings, "typesafe_key": "unrelated-secret"})

    def outputs(self, context="desktop-linux", host=PIPE, identity=IDENTITY):
        self.run.reset_mock()
        self.run.side_effect = [SimpleNamespace(stdout=s.encode()) for s in (context, host, identity, "")]

    def test_only_three_values_via_stdin_to_verified_container_id(self):
        for endpoint, image in ((PIPE, IMAGE), ("unix:///var/run/docker.sock", IMAGE[:-2] + "r" + "c"*32)):
            self.outputs(host=endpoint, identity=IDENTITY.replace(IMAGE, image))
            helper.main([])
            self.assertEqual(self.read.call_args.args[0], Path("hub/settings.json"))
            inspect, send = self.run.call_args_list[-2:]
            self.assertEqual(inspect.args[0][-1], SERVICE)
            self.assertEqual(send.args[0][:6], ["docker", "--host", endpoint, "exec", "-i", CID])
            self.assertEqual(json.loads(send.kwargs["input"]), self.settings)
            self.assertNotIn("unrelated-secret", str(send))
            self.assertNotIn("test-key", self.messages.getvalue())
            for call in self.run.call_args_list:
                self.assertNotIn("test-key", str(call.args))
                self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            compile(send.args[0][-1], "<container>", "exec")

    def test_explicit_file_and_disable_do_not_copy_inactive_key(self):
        self.env["DKHUB_SETTINGS_FILE"] = "custom.json"
        self.settings["enabled"] = False
        helper.main([])
        self.assertEqual(self.read.call_args.args[0], Path("custom.json"))
        self.assertNotIn("test-key", str(self.run.call_args))
        self.settings["enabled"] = True
        self.outputs()
        self.read.reset_mock()
        helper.main(["--disable"])
        self.read.assert_called_once()
        self.assertEqual(json.loads(self.run.call_args.kwargs["input"])["enabled"], False)
        self.assertNotIn("test-key", str(self.run.call_args))

    def test_rejects_remote_or_unrecognized_context_before_reading_settings(self):
        for context, host in (("other", PIPE), ("desktop-linux", "ssh://example.invalid"),
                              ("default", "tcp://localhost:2375"), ("default", "unix:///tmp/other.sock")):
            self.outputs(context, host)
            self.read.reset_mock()
            with self.assertRaises(SystemExit):
                helper.main([])
            self.read.assert_called_once()
            self.assertLessEqual(self.run.call_count, 2)
        self.env["DOCKER_HOST"] = "tcp://example.invalid"
        self.run.reset_mock()
        with self.assertRaises(SystemExit):
            helper.main([])
        self.run.assert_not_called()

    def test_invalid_project_or_container_cannot_receive_anything(self):
        for field in (CID, SERVICE, IMAGE, " " + PROJECT + " ", "managed", "true"):
            self.outputs(identity=IDENTITY.replace(field, " invalid "))
            self.read.reset_mock()
            with self.assertRaises(SystemExit):
                helper.main([])
            self.read.assert_called_once()
            self.assertEqual(self.run.call_count, 3)
        self.marker = "invalid:1"
        self.run.reset_mock()
        with self.assertRaises(SystemExit):
            helper.main([])
        self.run.assert_not_called()

    def test_docker_failure_is_redacted(self):
        self.run.side_effect = subprocess.CalledProcessError(1, ["test-key"], stderr="test-key")
        with self.assertRaises(SystemExit) as exc:
            helper.main([])
        self.assertNotIn("test-key", str(exc.exception) + self.messages.getvalue())
