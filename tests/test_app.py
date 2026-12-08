"""Tests for the web app, using a stand-in engine so they run in seconds.

Run: python -m unittest discover tests
"""
import base64
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from database import Database  # noqa: E402
from engine import Face, normalise  # noqa: E402


def photo(person):
    """A noisy (so 'sharp') picture whose blue channel says who it is."""
    image = np.random.default_rng(person).integers(0, 255, (240, 320, 3), np.uint8)
    image[:20, :20] = (person * 40, 0, 0)
    _, data = cv2.imencode(".png", image)
    return "data:image/png;base64," + base64.b64encode(data.tobytes()).decode()


class FakeEngine:
    def detect(self, image):
        if image[0, 0, 0] == 0:          # person 0 stands for "no face"
            return []
        return [Face((50, 50, 120, 120), (80, 90), (140, 90), 0.99)]

    def embed(self, image, face):
        vector = np.zeros(8)
        vector[int(image[0, 0, 0]) // 40] = 1
        return normalise(vector)


class FakeLiveness:
    score = 1.0

    def real_score(self, image, box):
        return self.score


class AppTest(unittest.TestCase):
    def make_database(self, folder):
        return Database(Path(folder.name) / "test.db")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = self.make_database(folder)
        self.data = Path(folder.name) / "liveness"
        self.liveness = FakeLiveness()
        app = create_app(FakeEngine(), self.db, self.liveness, self.data)
        self.client = app.test_client()
        self.sign_in("admin")
        self.start()

    def sign_in(self, role):
        user_id = self.db.add_user(f"{role}@example.org", "unused", role)
        with self.client.session_transaction() as session:
            session["user_id"] = user_id

    def start(self):
        self.client.post("/api/session/start", json={})

    def present(self):
        return self.client.get("/api/session").get_json()["present"]

    def enrol(self, person=1, name="Asha", code="A1", **extra):
        body = {"name": name, "code": code, "consent": True, "images": [photo(person)] * 3}
        return self.client.post("/api/enrol", json={**body, **extra})

    def recognise(self, person):
        return self.client.post("/api/recognize", json={"image": photo(person)}).get_json()["faces"]

    def test_marks_present_only_after_three_frames(self):
        self.assertEqual(self.enrol().status_code, 200)
        statuses = [self.recognise(1)[0]["status"] for _ in range(3)]
        self.assertEqual(statuses, ["checking", "checking", "present"])
        self.assertFalse(self.recognise(1)[0]["new"])
        self.assertEqual(len(self.present()), 1)

    def test_stranger_is_unknown(self):
        self.enrol()
        for _ in range(4):
            self.assertEqual(self.recognise(2)[0]["status"], "unknown")
        self.assertEqual(self.present(), [])

    def test_enrol_rules(self):
        self.assertEqual(self.enrol(consent=False).status_code, 400)
        self.assertEqual(self.enrol(person=0).status_code, 400)
        self.assertEqual(self.enrol(images=[photo(1), photo(2), photo(1)]).status_code, 400)
        self.assertEqual(self.enrol().status_code, 200)
        self.assertIn("already enrolled", self.enrol(code="A2").get_json()["error"])
        self.assertIn("already in use", self.enrol(person=2).get_json()["error"])

    def test_delete_removes_face_and_history(self):
        self.enrol()
        for _ in range(3):
            self.recognise(1)
        person_id = self.db.people()[0]["id"]
        self.assertEqual(self.client.delete(f"/api/people/{person_id}", json={}).status_code, 200)
        self.assertEqual(self.present(), [])
        self.assertEqual(self.recognise(1)[0]["status"], "unknown")

    def test_pages_and_csv(self):
        self.enrol(name="=cmd")
        for _ in range(3):
            self.recognise(1)
        for url in ("/", "/enrol", "/people", "/log", "/log?day=junk", "/liveness", "/alerts"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertIn("'=cmd", self.client.get("/log.csv").get_data(as_text=True))

    def test_spoof_is_not_marked_and_resets_the_count(self):
        self.enrol()
        self.recognise(1)
        self.recognise(1)
        self.liveness.score = 0.1
        self.assertEqual(self.recognise(1)[0]["status"], "spoof")
        self.liveness.score = 1.0
        self.assertEqual(self.recognise(1)[0]["status"], "checking")
        self.assertEqual(self.present(), [])

    def test_collect_and_delete_liveness_images(self):
        body = {"image": photo(1), "label": "screen", "session": "1700000000000"}
        for _ in range(2):
            self.assertTrue(self.client.post("/api/liveness/data", json=body).get_json()["saved"])
        none = self.client.post("/api/liveness/data", json={**body, "image": photo(0)})
        self.assertFalse(none.get_json()["saved"])
        for bad in ({"label": "../x"}, {"session": "../../etc"}):
            reply = self.client.post("/api/liveness/data", json={**body, **bad})
            self.assertEqual(reply.status_code, 400)
        summary = self.client.get("/api/liveness/data").get_json()
        self.assertEqual(summary["screen"], {"sessions": 1, "images": 2})
        self.client.delete("/api/liveness/data", json={})
        summary = self.client.get("/api/liveness/data").get_json()
        self.assertEqual(summary["screen"]["images"], 0)

    def test_finish_clears_the_list_but_keeps_the_record(self):
        self.enrol()
        for _ in range(3):
            self.recognise(1)
        state = self.client.post("/api/session/finish", json={}).get_json()
        self.assertEqual((state["started_at"], state["present"]), (None, []))
        for _ in range(3):                      # nothing is marked once finished
            self.assertEqual(self.recognise(1)[0]["status"], "checking")
        self.start()
        self.assertEqual(self.present(), [])
        self.assertTrue(self.recognise(1)[0]["new"])
        csv = self.client.get("/log.csv").get_data(as_text=True).splitlines()
        self.assertEqual([line.split(",")[0] for line in csv[1:]], ["1", "2"])

    def test_one_alert_per_stranger_and_delete(self):
        self.enrol()
        for _ in range(8):
            self.recognise(2)
        self.assertEqual([a["kind"] for a in self.db.alerts()], ["unknown"])
        for _ in range(3):
            self.recognise(3)
        self.assertEqual(len(self.db.alerts()), 2)
        first = self.db.alerts()[0]["id"]
        picture = self.client.get(f"/alerts/{first}.jpg")
        self.assertEqual((picture.status_code, picture.data[:2]), (200, b"\xff\xd8"))
        self.assertEqual(self.client.delete(f"/api/alerts/{first}", json={}).status_code, 200)
        self.assertEqual(self.client.get(f"/alerts/{first}.jpg").status_code, 404)
        self.client.delete("/api/alerts", json={})
        self.assertEqual(self.db.alerts(), [])

    def test_spoof_alert_goes_away_with_the_person(self):
        self.enrol()
        self.liveness.score = 0.1
        for _ in range(3):
            self.recognise(1)
        self.assertEqual([(a["kind"], a["name"]) for a in self.db.alerts()], [("spoof", "Asha")])
        self.db.delete_person(self.db.people()[0]["id"])
        self.assertEqual(self.db.alerts(), [])

    def test_rejects_bad_requests(self):
        self.assertEqual(self.client.post("/api/recognize", data="x").status_code, 400)
        self.assertEqual(
            self.client.post("/api/recognize", json={"image": "data:,@@"}).status_code, 400)
        self.assertEqual(self.client.get("/", headers={"Host": "evil.example"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
