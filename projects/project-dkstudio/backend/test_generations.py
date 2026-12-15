"""Exercise the same queued jobs and worker that the browser uses, without network."""
import os
from unittest.mock import patch
from fastapi import HTTPException

from director import analyze
from filmmaker import Story, RecordingPlan, EditorialReview, Setups
from generations import process_one
from test_api import DatabaseTestCase


class GenerationTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.idea = self.create("Ein Spaziergang")["id"]
        self.data = {"projects":[self.idea], "title":"Zu Fuß"}
        self.enterContext(patch("engine.available",return_value=True))
        self.enterContext(patch("generations.time.sleep"))
        self.enterContext(patch.dict(os.environ, {"DKSTUDIO_USD_PER_MILLION_INPUT":"2",
                         "DKSTUDIO_USD_PER_MILLION_OUTPUT":"4","DKSTUDIO_TOKENS_STORY":"6200"}))
        self.failing_phase = None
        self.bad_review = False
        self.history = []
        self.enterContext(patch("engine.complete",side_effect=self.provider))

    def provider(self,prompt,context,model,*,meter,budget):
        self.history.append(model)
        meter("test",None)
        if self.failing_phase is model:
            raise HTTPException(504,"Zeitüberschreitung")
        meter("test",dict(input_tokens=100,output_tokens=200))
        if model is Story:
            self.assertEqual(budget,6200)
            return Story(analysis=analyze(list(context["sources"].values()),False),
                         arc=[dict(title="Weg",purpose="Bewegung",subjects=[0])])
        beat=dict(title="Schritte", image="Gehen",evidence=[0],priority="normal",timing="Unterwegs",
                  cut_seconds=10,overlay=False,interval_days=0)
        if model is RecordingPlan:
            return RecordingPlan(acts=[dict(title="Weg",purpose="Gehen",scenes=[dict(title="Schritte",shots=[beat])])])
        if model is EditorialReview:
            if self.bad_review:
                self.bad_review = False
                return EditorialReview(acts=[],removed=[],questions=[])
            return EditorialReview(acts=[
                dict(title="Losgehen",purpose="Einstieg",scenes=[
                    dict(title="Blick",shots=[dict(beat,title="Detail",overlay=True,cut_seconds=90)]),
                    dict(title="Weg",shots=[0])]),
                dict(title="Ankommen",purpose="Ende",scenes=[dict(title="Ort",shots=[dict(beat,title="Ziel")])])
            ],questions=[],removed=[])
        assert model is Setups
        return Setups(shots=[dict(index=i,task=f"Filme die Schritte von Seite {i}.",framing="Nah",
                    position="Links",angle="Schräg",height="Kniehöhe",motion="Fest",composition="Mittig",
                    light="Seitlich",sound="Original",mode="Echtzeit",reason="Takt zeigen",
                    principle="Licht",raw_seconds=12) for i in context["batch"]])

    def start(self):
        response=self.client.post("/api/generations",json=self.data)
        self.assertEqual(response.status_code,202,response.text)
        self.url="/api/generations/"+str(response.json()["id"])
        self.assertEqual(response.json()["state"],"queued")

    def test_one_click_revision_metrics_and_storage(self):
        self.start()
        self.assertEqual(self.client.post("/api/generations",json=self.data).status_code,409)
        self.bad_review=True
        self.assertTrue(process_one())
        job=self.client.get(self.url).json()
        self.assertEqual(job["state"],"done",job)
        self.assertEqual(job,self.client.get(f"/api/generations?project={self.idea}").json())
        self.assertEqual(self.history,[Story,RecordingPlan,EditorialReview,EditorialReview,Setups])
        self.assertEqual((job["calls"],job["input_tokens"],job["output_tokens"]),(5,500,1000))
        self.assertAlmostEqual(job["cost_usd"],.005)
        saved=self.client.get('/api/films/'+str(job["film_id"])).json()
        self.assertEqual(saved["timing"]["seconds"],20)
        self.assertEqual(saved["board"]["acts"][0]["scenes"][0]["quests"][0]["cut_seconds"],10)
        self.assertFalse(process_one())

    def test_resume_reuses_earlier_steps(self):
        self.start()
        self.failing_phase=Setups
        process_one()
        job=self.client.get(self.url).json()
        self.assertEqual((job["state"],job["calls"]),("failed",5))
        self.assertIsNone(job["film_id"])
        self.failing_phase=None
        self.assertEqual(self.client.post(self.url+"/resume").status_code,202)
        process_one()
        result=self.client.get(self.url).json()
        self.assertEqual(result["state"],"done",result)
        self.assertEqual(self.history,[Story,RecordingPlan,EditorialReview,Setups,Setups,Setups])
        self.assertIsNone(result["cost_usd"])
        self.assertEqual(self.client.post(self.url+"/resume").status_code,409)

    def test_resume_changed_context_and_crash_recovery(self):
        self.start()
        self.failing_phase=RecordingPlan
        process_one()
        self.failing_phase=None
        self.client.post(f"/api/ideas/{self.idea}/entries",json={"revision":0,"body":"Rückweg"})
        with self.connect() as db:
            db.execute("UPDATE film_jobs SET state='running'")
        process_one()
        self.assertEqual(self.history.count(Story),2)
        self.assertEqual(self.client.get(self.url).json()["state"],"done")

    def test_no_ai_no_fallback(self):
        with patch("engine.available",return_value=False):
            self.assertEqual(self.client.post("/api/generations",json=self.data).status_code,503)
        self.assertEqual(self.client.get(f"/api/films?project={self.idea}").json(),[])
