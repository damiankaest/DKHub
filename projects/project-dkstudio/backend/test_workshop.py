from unittest.mock import patch

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from database import ensure_schema
from test_api import DatabaseTestCase


class WorkshopTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.ai = self.enterContext(patch("entries.assist", return_value="Quiz mit Buzzer"))
        self.idea = self.create("Modulare Spielestation")
        self.path = f"/api/ideas/{self.idea['id']}"
        self.url = self.path + "/entries"
        self.revision = 0

    def send(self, path="", status=200, method="POST", **fields):
        result = self.client.request(method, self.url + path, json={"revision": self.revision, **fields})
        self.assertEqual(result.status_code, status, result.text)
        if status == 200:
            self.revision += 1
            self.assertEqual(result.json()["revision"], self.revision)
            return result.json()["entries"]

    def test_free_contributions_and_images(self):
        self.send(status=422, body="   ")
        self.send(status=422, picture="Zm9v")
        entry, = self.send(body="NFC", section="Technik", picture="iVBORw0KGgo=")
        path = f"/{entry['id']}"
        self.assertTrue(entry["confirmed"])
        self.assertIsNone(entry["tool"])
        edited, = self.send(path, method="PUT", body="NFC-Erkennung")
        self.assertEqual(edited["section"], "")
        self.assertTrue(edited["has_picture"])
        self.assertEqual(self.client.get(self.url + path + "/picture").headers["content-type"], "image/png")
        self.send(path, method="PUT", body="NFC", picture=None)
        self.assertEqual(self.client.get(self.url + path + "/picture").status_code, 404)
        self.assertEqual(self.send(path + "/remove"), [])
        self.ai.assert_not_called()

    def test_drafts_only_after_confirmation(self):
        self.send(body="Runde Platten")
        self.send("/assist", tool="suggest", status=422)
        self.ai.assert_not_called()
        _, draft = self.send("/assist", tool="suggest", request="Weitere Spiele?")
        self.assertFalse(draft["confirmed"])
        self.send("/assist", tool="summary")
        self.assertEqual(len(self.ai.call_args.args[1]["thoughts"]), 1)
        path = f"/{draft['id']}"
        self.send(path, method="PUT", body="Buzzer mit Licht")
        self.send(path + "/accept")
        self.send("/assist", tool="structure")
        self.assertEqual(self.ai.call_args.args[1]["thoughts"][-1],
                         {"body": "Buzzer mit Licht", "section": "", "tool": "suggest"})

    def test_stale_writes_and_failures(self):
        self.send(body="Licht")
        self.send(status=409, revision=0, body="alt")
        self.ai.side_effect = HTTPException(504, "Timeout")
        self.send("/assist", tool="summary", status=504)
        self.assertEqual(len(self.send(body="Ton")), 2)
        other = self.create("Andere Idee")
        self.assertEqual(self.client.get(f"/api/ideas/{other['id']}/workshop").json()["entries"], [])

    def test_previous_decisions_survive_restart_and_edits(self):
        with self.connect() as db:
            step = dict(kind="question", prompt="Größe?", hint="", options=[])
            db.execute("""INSERT INTO idea_steps (idea_id, mode, payload, state, decision)
                          VALUES (%s,'discover',%s,'answered',%s)""",
                       (self.idea["id"], Jsonb(step), Jsonb({"selected": [], "text": "80 x 80 cm"})))
        self.send(body="Wechselplatten")
        self.client.patch(self.path, json={"description": "Spielestation im Garten"})
        self.revision += 1
        ensure_schema.cache_clear()
        work = self.client.get(self.path + "/workshop").json()
        self.assertEqual(work["original"]["description"], self.idea["description"])
        self.assertEqual(work["entries"][0]["body"], "Wechselplatten")
        self.send("/assist", tool="technical", request="Wie groß?")
        self.assertEqual(self.ai.call_args.args[1]["decisions"][0]["text"], "80 x 80 cm")
        self.assertEqual(self.client.delete(self.path).status_code, 204)
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM idea_entries").fetchone()[0], 0)
