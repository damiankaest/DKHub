import os
import hashlib
import io
import json
import zipfile
import struct
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from database import ensure_schema
from director import Analysis, Advice, analyze, build, quests, schedule
from films import Proposal
from test_api import DatabaseTestCase


def atom(name, content):
    return struct.pack(">I4s", 8+len(content), name) + content


MOVIE = atom(b"ftyp", b"qt  ") + atom(b"moov", atom(b"mvhd", struct.pack(">5I", 0, 3790000000, 0, 100, 1450)))


class DecisionTests(unittest.TestCase):
    def test_schedule_and_reproducibility(self):
        for text, story in [("Spagat lernen über Wochen", "Lernreise"),
                            ("Rezept kochen", "Prozess"), ("Experiment", "Experiment"),
                            ("Garage aufräumen", "Veränderung")]:
            data = analyze([text], False)
            board, decision = build(text, [text], data, 500)
            self.assertEqual((board, decision), build(text, [text], data, 500))
            self.assertEqual(decision["story"], story)
            plan = schedule(board)
            self.assertLess(plan["seconds"], sum(q.cut_seconds for q in quests(board)))
            self.assertLessEqual(plan["seconds"], 500)
            if plan["seconds"] < 425:
                self.assertTrue(any("Wenig Inhalt" in w for w in plan["warnings"]))
            self.assertEqual(sum(map(sum, plan["scenes"])), plan["seconds"])

    def test_no_reenactment(self):
        sources = ["Garage bereits aufgeräumt"]
        board, _ = build("Garage", sources, analyze(sources, False))
        patterns = {q.guidance.pattern for q in quests(board)}
        self.assertIn("Archive", patterns)
        self.assertFalse({"Before-After", "Process"} & patterns)

    def test_invalid_output(self):
        with self.assertRaises(ValidationError):
            Advice(index=0, task=" ")
        with self.assertRaises(ValidationError):
            Analysis.model_validate({"findings": [{"source": 1, "features": ["invented"], "state": "past"}],
                                     "assumptions": [], "unknown": []})


class FilmTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, DKSTUDIO_MEDIA_DIR=self.path))
        self.idea = self.create("Garage aufräumen")["id"]
        self.other = self.create("Werkbank bauen")["id"]

    def post(self, url, data):
        result = self.client.post("/api/"+url, json=data)
        self.assertTrue(result.is_success, result.text)
        return result.json()

    def plan(self, projects=None):
        preview = self.post("films/preview", {"title":"Film", "projects":projects or [self.idea,self.other]})
        return self.post("films", {k:preview[k] for k in ("projects","board","analysis","revisions","ai")})

    def upload(self):
        meta = self.post("media", {"project": self.idea, "name":"Test.mov", "size":len(MOVIE)})
        url = "/api/media/" + meta["id"]
        self.assertEqual(self.client.put(url+"?offset=0", content=MOVIE[:10]).status_code, 200)
        self.assertEqual(self.client.put(url+"?offset=0", content=b"x").status_code, 409)
        self.assertEqual(self.client.get(url+"/offset").json()["received"], 10)
        self.assertTrue(self.client.put(url+"?offset=10", content=MOVIE[10:]).json()["ready"])
        self.assertEqual(self.client.put(url+"?offset=0", content=MOVIE).status_code, 409)
        return meta["id"]

    def library(self):
        return self.client.get(f"/api/media?project={self.idea}").json()

    def test_resume_checksum_and_cancel(self):
        digest = hashlib.sha256(MOVIE).hexdigest()
        data = dict(project=self.idea, name="same.mov", size=len(MOVIE), sha256=digest)
        key = self.post("media", data)["id"]
        url = "/api/media/" + key
        self.assertTrue(self.client.put(url+"?offset=0", content=MOVIE[:10]).is_success)
        ensure_schema.cache_clear()
        self.assertEqual(self.library()["pending"][0]["received"],10)
        wrong = MOVIE[10:-1] + b"x"
        self.assertEqual(self.client.put(url+"?offset=10", content=wrong).status_code,422)
        self.assertTrue(self.client.put(url+"?offset=10", content=MOVIE[10:]).is_success)
        self.assertEqual(self.client.delete(url+"/partial").status_code,404)
        key = self.post("media", data)["id"]
        self.assertTrue(self.client.delete("/api/media/"+key+"/partial").is_success)
        self.assertEqual(self.library()["pending"],[])

    def test_membership_and_export_preserve_shared_original(self):
        key = self.upload()
        film = self.plan()
        for quest in film["board"]["acts"][0]["scenes"][0]["quests"][:2]:
            self.post(f"media/{key}/takes", {"quest":quest["id"]})
        url = f"/api/films/{film['id']}"
        payload = {"projects":[self.other,self.create("Neu")["id"]], "revision":0}
        result = self.client.put(url+"/projects",json=payload)
        self.assertEqual(result.json()["projects"],payload["projects"])
        self.assertEqual(self.client.put(url+"/projects",json=payload).status_code,409)
        self.assertEqual(self.client.get(f"/api/films?project={self.idea}").json(),[])
        response = self.client.get(url+"/export")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            meta, original = archive.namelist()
            self.assertEqual(archive.read(original), MOVIE)
            qs = json.loads(archive.read(meta))["storyboard"]["acts"][0]["scenes"][0]["quests"]
            self.assertEqual([q["takes"][0]["path"] for q in qs[:2]], [original,original])

    def test_audit_and_time(self):
        from director import time_state
        from films import Audit, Check
        self.assertEqual(time_state("Noch nicht gebaut"), "planned")
        self.assertEqual(time_state("Funktion gestrichen"), "excluded")
        self.assertNotIn("problem", analyze(["Keine Probleme"],False).findings[0].features)
        film = self.plan()
        self.post(f"ideas/{self.idea}/entries", {"revision":0,"body":"Zusätzliche Beleuchtung dokumentieren"})
        url = f"films/{film['id']}/audit"
        report = self.post(url, {"revision":0})
        self.assertIn("Lücke", [i["kind"] for i in report["issues"]])
        invalid = Check(kind="Zeitfolge", sources=[9999], quest=0, note="unbekannt")
        with patch("engine.complete",return_value=Audit(issues=[invalid])):
            self.assertEqual(self.client.post("/api/"+url,json={"revision":0,"ai":True}).status_code,502)

    def test_inbox_reorder_delete_and_restart(self):
        key = self.upload()
        self.assertEqual(self.library()["takes"], [])
        self.assertEqual(self.library()["assets"][0]["duration"], 14.5)
        first = self.plan()
        second = self.plan()
        self.assertEqual(len(self.client.get(f"/api/films?project={self.other}").json()), 2)
        b = first["board"]
        intro = b["acts"][0]["scenes"][0]["quests"][0]
        q = b["acts"][1]["scenes"][0]["quests"].pop(0)
        self.post(f"media/{key}/takes", {"quest":q["id"]})
        another = second["board"]["acts"][1]["scenes"][0]["quests"][0]
        self.post(f"media/{key}/takes", {"quest":another["id"]})
        q.update(title="Umgestellt",status="done")
        b["acts"][-1]["scenes"][0]["quests"].append(q)
        url = f"/api/films/{first['id']}"
        result = self.client.put(url, json={"board": b})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.put(url, json={"board": b}).status_code, 409)
        ensure_schema.cache_clear()
        saved = self.client.get(url).json()["board"]
        self.assertEqual(saved["acts"][0]["scenes"][0]["quests"][0], intro)
        self.assertEqual(intro["status"], "open")
        self.assertEqual(len(self.library()["takes"]), 2)
        self.assertIn("Umgestellt", {t["title"] for t in self.library()["takes"]})
        saved["acts"][-1]["scenes"][0]["quests"].pop()
        self.assertEqual(self.client.put(url, json={"board":saved}).status_code, 409)
        self.assertEqual(self.client.put(url, json={"board":saved,"removed":[q["id"]]}).status_code, 200)
        self.assertEqual(len(self.library()["takes"]), 1)
        self.assertEqual(self.client.get(f"/api/media/{key}/original").content, MOVIE)
        self.assertEqual(self.client.delete(f"/api/ideas/{self.idea}").status_code, 409)

    def test_intervals_and_takes(self):
        learning = self.create("Spagat lernen über mehrere Wochen")["id"]
        film = self.plan([self.idea, learning])
        url = f"/api/films/{film['id']}"
        def recurring():
            return next(q for a in self.client.get(url).json()["board"]["acts"]
                        for s in a["scenes"] for q in s["quests"] if q["interval_days"])
        quest = recurring()["id"]
        ids = [self.upload() for _ in range(3)]
        event = self.post(f"media/{ids[0]}/takes", {"quest":quest, "milestone":"Woche 1"})["event"]
        self.post(f"media/{ids[1]}/takes", {"quest":quest,"event":event})
        self.post(f"media/{ids[2]}/takes", {"quest":quest,"occurred":"2026-02-01T10:00:00Z"})
        self.assertEqual(len({t["event_id"] for t in self.library()["takes"]}), 2)
        self.assertEqual(recurring()["status"], "open")
        self.assertTrue(self.client.delete(f"/api/media/{ids[0]}/takes/{event}").is_success)
        self.assertEqual(len(self.library()["assets"]), 3)

    def test_paths_and_invalid_movie(self):
        for name in ("../test.mp4", r"C:\test.mov", "test.html", "test.mp4.exe"):
            self.assertEqual(self.client.post("/api/media", json=dict(project=self.idea,name=name,size=10)).status_code,422)
        key = self.post("media", dict(project=self.idea,name="a.mp4",size=5))["id"]
        self.assertEqual(self.client.put(f"/api/media/{key}?offset=0",content=b"wrong").status_code,422)
        self.assertFalse(self.library()["assets"])

    def test_missing_docker_mount(self):
        with patch.dict(os.environ, {"DKSTUDIO_MEDIA_DIR":""}), patch("media.Path.exists",return_value=True), \
                patch("media.Path.is_mount",return_value=False):
            self.assertIn("/data",self.library()["storage_error"])
            result = self.client.post("/api/media", json=dict(project=self.idea,name="video.mp4",size=500))
            self.assertEqual(result.status_code,503)

    def test_ai_preview_and_placement(self):
        idea = self.create("Gulasch kochen")["id"]
        from filmmaker import Story, RecordingPlan, EditorialReview, Setups
        self.post(f"ideas/{idea}/entries", {"revision":0,"body":"Zwiebeln anrösten", "section":"Rezept"})
        def fake(prompt, context, model):
            if model is Story:
                self.assertEqual(context["projects"][0]["confirmed_items"][0]["body"],"Zwiebeln anrösten")
                return Story(analysis=analyze(list(context["sources"].values()),False), arc=[dict(title="Im Topf",purpose="Garen",subjects=[0,1])])
            if model is RecordingPlan:
                return RecordingPlan(acts=[
                    dict(title=title,purpose="Gericht zeigen",scenes=[dict(title="Topf", shots=[
                        dict(title=name,image="Nah am Topf",evidence=[i],priority="normal",timing="Beim Kochen",
                             cut_seconds=10,overlay=False,interval_days=0)])])
                    for i,(title,name) in enumerate([("Der leere Topf","Topfrand"),("Der Duft","Zwiebeln rösten")])])
            if model is EditorialReview:
                return EditorialReview(acts=[dict(title=item["act"],purpose=item["purpose"],
                    scenes=[dict(title=item["scene"],shots=[item["id"]])]) for item in context["draft"]],
                    removed=[],questions=[])
            self.assertIs(model,Setups)
            return Setups(shots=[dict(index=i,task=f"Nah an den Topf. Einstellung {i}",framing="Nah",
                      position="Links",angle="Schräg",height="Auf Tischhöhe",motion="Fest",composition="Mittig",
                      light="Seitlich",sound="Original",mode="Echtzeit",reason="Struktur zeigen",
                      principle="Licht",raw_seconds=25) for i in context["batch"]])
        data = {"projects":[idea],"title":"Rezept","ai":True}
        with patch("engine.complete", side_effect=fake):
            preview = self.post("films/preview",data)
        self.assertIn("Nah an den Topf.",str(preview))
        saved = self.post("films", {k:preview[k] for k in ("projects","board","analysis","revisions","ai")})
        def contents(board):
            return [(a["title"],s["title"],q["title"],q["guidance"])
                    for a in board["acts"] for s in a["scenes"] for q in s["quests"]]
        self.assertEqual(contents(saved["board"]),contents(preview["board"]))
        self.assertEqual(saved["decision"]["version"],"2.1")
        with patch("engine.complete", return_value=Story(analysis=Analysis(findings=[],assumptions=[],unknown=[]),arc=[])):
            self.assertEqual(self.client.post("/api/films/preview",json=data).status_code,502)
        film = self.plan([idea])
        scene = film["board"]["acts"][2]["scenes"][0]
        with patch("engine.complete", return_value=Proposal(scene=scene["id"],after=0,task="Von oben filmen.")):
            result = self.post(f"films/{film['id']}/suggest",dict(scene=scene["id"],title="Würzen",ai=True))
        self.assertEqual(result["quest"]["guidance"]["task"], "Von oben filmen.")
        self.assertEqual(self.client.get(f"/api/films/{film['id']}").json()["board"],film["board"])

    def test_complex_project_and_review_protect_recorded_shots(self):
        features = ["mechanischer Umbau", "Spielbretter", "Spielererkennung", "Buzzer", "Licht", "Sound"]
        idea = self.create(", ".join(features), title="Outdoor-Spieltisch")["id"]
        film = self.plan([idea, self.idea])
        titles = [s["title"] for a in film["board"]["acts"] for s in a["scenes"]]
        for feature in features:
            self.assertTrue(any(feature in title for title in titles))
        recorded = film["board"]["acts"][0]["scenes"][0]["quests"][0]["id"]
        self.post(f"media/{self.upload()}/takes", {"quest":recorded})

        def fake(prompt, context, model):
            return model(shots=[Advice(index=i, task="Kamera ruhig halten.") for i in context["shots"]])

        with patch("engine.complete", side_effect=fake):
            changes = self.post(f"films/{film['id']}/review", {"revision":0, "focus":"Mehr Ruhe"})
        self.assertTrue(changes)
        self.assertNotIn(recorded, [c["id"] for c in changes])
