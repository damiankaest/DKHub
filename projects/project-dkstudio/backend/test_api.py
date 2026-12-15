"""HTTP integration tests against PostgreSQL using libpq's PG* settings."""

import unittest
from datetime import datetime
from functools import partial
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql

from app import app
from database import ensure_schema


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        # Restrict every request to its own fresh test schema, without a public fallback.
        name = f"dkstudio_test_{uuid4().hex}"
        schema = sql.Identifier(name)
        db = self.enterContext(psycopg.connect(connect_timeout=3, autocommit=True))
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        self.addCleanup(db.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
        self.connect = partial(psycopg.connect, options=f"-csearch_path={name}")
        self.enterContext(patch("database.psycopg.connect", self.connect))
        ensure_schema.cache_clear()
        self.addCleanup(ensure_schema.cache_clear)
        self.enterContext(patch.dict("os.environ", DKSTUDIO_WORKER="0"))
        self.client = self.enterContext(TestClient(app))

    def create(self, description, **fields):
        response = self.client.post("/api/ideas", json={"description": description, **fields})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()


class IdeaApiTests(DatabaseTestCase):
    def test_dkhub_endpoints_and_empty_studio(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        project = self.client.get("/api/project").json()
        self.assertEqual(project["name"], "DKStudio")
        self.assertTrue(project["postgres"])
        self.assertFalse(project["sqlite"])
        self.assertEqual(self.client.get("/api/ideas").json(), [])
        self.assertEqual(self.client.get("/api/notes").status_code, 404)

    def test_existing_template_data_stays_separate(self):
        with self.connect() as db:
            db.execute("CREATE TABLE notes (id bigint PRIMARY KEY, text text NOT NULL)")
            db.execute("INSERT INTO notes VALUES (1, 'Bisheriger Inhalt')")
        self.assertEqual(self.client.get("/api/ideas").json(), [])
        self.create("Neuer Gedanke")
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT * FROM notes").fetchall(), [(1, "Bisheriger Inhalt")])

    def test_overview_includes_older_ideas_with_neutral_covers(self):
        created = [self.create(f"Idee {index}") for index in range(52)]
        self.assertTrue(all(not idea["cover_selected"] for idea in created))
        self.assertEqual(self.client.get("/api/ideas").json(), created[::-1])

    def test_phase_two_covers_are_retained_but_only_shown_by_explicit_choice(self):
        with self.connect() as db:
            db.execute("""CREATE TABLE ideas (
                id bigint PRIMARY KEY, title text, description text, status text, cover smallint,
                archived boolean, created_at timestamptz, updated_at timestamptz
            )""")
            db.execute("INSERT INTO ideas VALUES (7, 'Alt', 'Text', 'spark', 4, false, now(), now())")
        url = "/api/ideas/7"
        legacy = self.client.get(url).json()
        self.assertEqual(legacy["cover"], 4)
        self.assertFalse(legacy["cover_selected"])
        selected = self.client.patch(url, json={"cover": 4}).json()
        self.assertTrue(selected["cover_selected"])
        ensure_schema.cache_clear()
        self.assertEqual(self.client.get(url).json(), selected)
        cleared = self.client.patch(url, json={"cover": None}).json()
        self.assertFalse(cleared["cover_selected"])
        self.assertEqual(cleared["cover"], 4)
        self.assertFalse(self.client.patch(url, json={"title": "Umbenannt"}).json()["cover_selected"])

    def test_quick_capture_persists_across_schema_initialization(self):
        idea = self.create("  Licht & Schatten 🌒\nDraußen drehen.  ")
        self.assertEqual(idea["description"], "Licht & Schatten 🌒\nDraußen drehen.")
        self.assertEqual(idea["title"], "Licht & Schatten 🌒")
        self.assertEqual(idea["status"], "spark")
        self.assertFalse(idea["archived"])
        self.assertIsNotNone(datetime.fromisoformat(idea["created_at"]).tzinfo)
        ensure_schema.cache_clear()
        second = self.create("a" * 2000, cover=None)
        self.assertEqual(second["title"], "a" * 99 + "…")
        self.assertEqual(second["description"], "a" * 2000)
        self.assertFalse(second["cover_selected"])
        self.assertEqual(self.client.get("/api/ideas").json(), [second, idea])

    def test_edit_archive_restore_and_delete(self):
        idea = self.create("Rundgang", title="  Alte Mühle  ", status="developing", cover=5)
        self.assertEqual(idea["title"], "Alte Mühle")
        self.assertEqual(idea["status"], "developing")
        self.assertEqual(idea["cover"], 5)
        self.assertTrue(idea["cover_selected"])
        other = self.create("Landschaft im Nebel")
        url = f"/api/ideas/{idea['id']}"
        changes = {"title": "Am Fluss", "description": "Blaue Stunde", "status": "concept", "cover": 0}
        edited = self.client.patch(url, json=changes).json()
        self.assertGreater(datetime.fromisoformat(edited["updated_at"]), datetime.fromisoformat(idea["updated_at"]))
        self.assertEqual(edited, {**idea, **changes, "updated_at": edited["updated_at"]})
        for archived in (True, False):
            updated = self.client.patch(url, json={"archived": archived}).json()
            self.assertEqual(updated, {**edited, "archived": archived, "updated_at": updated["updated_at"]})
            self.assertEqual(self.client.get(url).json(), updated)
            self.assertEqual(self.client.get("/api/ideas").json(), [updated, other])

        deleted = self.client.delete(url)
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(deleted.content, b"")
        self.assertEqual(self.client.get("/api/ideas").json(), [other])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, json={"title": "Test"}).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)

    def test_invalid_data_does_not_change_storage(self):
        idea = self.create("Original")
        for invalid in (
            {}, {"description": " \n "}, {"description": "a" * 2001}, {"description": "\x00"},
            {"title": " "}, {"title": "x" * 101}, {"status": "unknown"}, {"status": None},
            {"cover": -1}, {"cover": 6}, {"cover": True}, {"cover_selected": True},
            {"archived": "true"}, {"id": 2}, {"cover": None, "title": None},
        ):
            with self.subTest(payload=invalid):
                create_payload = {"description": "Neu", **invalid} if invalid else {}
                self.assertEqual(self.client.post("/api/ideas", json=create_payload).status_code, 422)
                self.assertEqual(self.client.patch(f"/api/ideas/{idea['id']}", json=invalid).status_code, 422)
        self.assertEqual(self.client.get("/api/ideas").json(), [idea])

    def test_unavailable_database_can_recover(self):
        with patch("database.psycopg.connect", side_effect=psycopg.OperationalError("offline")):
            self.assertEqual(self.client.get("/health").status_code, 503)
            self.assertEqual(self.client.get("/api/ideas").status_code, 503)
        self.assertEqual(self.client.get("/health").status_code, 200)
