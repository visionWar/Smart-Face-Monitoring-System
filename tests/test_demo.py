"""The public demo must work without an account and save nothing."""
import base64
import re
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from app import create_app  # noqa: E402
from database import Database  # noqa: E402
from demo import jpeg_size  # noqa: E402
from tests.test_app import FakeEngine, FakeLiveness  # noqa: E402


def frame(person, width=320, height=240):
    """A noisy JPEG whose top-left block says who it is (0 means nobody)."""
    image = np.random.default_rng(person).integers(0, 255, (height, width, 3), np.uint8)
    image[:32, :32] = (person * 40 + 20 if person else 0, 0, 0)
    data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 100])[1]
    return "data:image/jpeg;base64," + base64.b64encode(data.tobytes()).decode()


class DemoTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "test.db")
        self.liveness = FakeLiveness()
        self.app = create_app(FakeEngine(), self.db, self.liveness, Path(folder.name) / "l")
        self.visitors = self.app.extensions["demo_visitors"]
        self.gap, config.DEMO_FRAME_GAP = config.DEMO_FRAME_GAP, 0
        self.addCleanup(setattr, config, "DEMO_FRAME_GAP", self.gap)

    def visitor(self):
        client = self.app.test_client()
        page = client.get("/login").get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        self.assertEqual(client.post("/demo/start", data={"csrf": token}).location, "/demo")
        return client

    def enrol(self, client, person=1, **extra):
        body = {"name": "Ravi", "consent": True, "images": [frame(person)] * 5, **extra}
        return client.post("/demo/api/enrol", json=body)

    def status(self, client, person):
        reply = client.post("/demo/api/recognize", json={"image": frame(person)})
        return reply.get_json()["faces"][0]["status"]

    def test_full_demo_saves_nothing(self):
        client = self.visitor()
        self.assertEqual(client.get("/demo").status_code, 200)
        self.assertEqual(self.enrol(client).status_code, 200)
        self.assertEqual([self.status(client, 1) for _ in range(3)],
                         ["checking", "checking", "present"])
        self.assertEqual(self.status(client, 2), "unknown")
        self.liveness.score = 0.1
        self.assertEqual(self.status(client, 1), "spoof")
        self.assertEqual((self.db.people(), self.db.alerts(), self.db.open_session()),
                         ([], [], None))
        client.post("/demo/api/end", json={})
        self.assertEqual(len(self.visitors), 0)
        self.assertEqual(self.enrol(client).status_code, 400)

    def test_visitors_cannot_see_each_other_or_the_portal(self):
        first, second = self.visitor(), self.visitor()
        self.enrol(first, 1)
        self.enrol(second, 2)
        self.assertEqual(self.status(second, 1), "unknown")
        for url in ("/", "/people", "/log", "/alerts"):
            self.assertEqual(first.get(url).location, "/login", url)
        self.assertEqual(first.post("/api/recognize", json={}).status_code, 401)

    def test_limits(self):
        stranger = self.app.test_client()
        self.assertEqual(self.enrol(stranger).status_code, 400)
        self.assertEqual(stranger.post("/demo/start").location, "/login?expired=1")
        client = self.visitor()
        self.assertEqual(self.enrol(client, consent=False).status_code, 400)
        blank = cv2.imencode(".jpg", np.zeros((1500, 2000, 3), np.uint8))[1].tobytes()
        wide = "data:image/jpeg;base64," + base64.b64encode(blank).decode()
        heavy = frame(1, 900, 700)                      # too many bytes
        for picture in (wide, heavy):
            reply = self.enrol(client, images=[picture] * 5)
            self.assertEqual(reply.status_code, 400)
        for _ in range(6):
            self.visitor()
        self.assertLessEqual(len(self.visitors), 3)      # per address

    def test_old_data_expires(self):
        client = self.visitor()
        self.enrol(client)
        old, config.DEMO_SECONDS = config.DEMO_SECONDS, -1
        self.addCleanup(setattr, config, "DEMO_SECONDS", old)
        self.assertEqual(self.enrol(client).status_code, 400)
        self.assertEqual(len(self.visitors), 0)

    def test_some_bad_photos_are_skipped(self):
        client = self.visitor()
        nobody, me = frame(0), frame(1)
        mixed = [nobody, me, nobody, me, nobody]
        self.assertEqual(self.enrol(client, images=mixed).status_code, 200)
        poor = self.enrol(client, images=[nobody] * 4 + [me])
        self.assertEqual(poor.status_code, 400)
        self.assertIn("exactly one face", poor.get_json()["error"])

    def test_jpeg_size(self):
        raw = base64.b64decode(frame(1, 640, 480).split(",")[1])
        self.assertEqual(jpeg_size(raw), (640, 480))
        self.assertIsNone(jpeg_size(b"\x89PNG not a jpeg"))


if __name__ == "__main__":
    unittest.main()
