"""Sign-in rules, and the same app running on the MongoDB storage."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mongomock  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

from app import create_app  # noqa: E402
from auth import create_user  # noqa: E402
from database import Database  # noqa: E402
from mongo_database import MongoDatabase  # noqa: E402
from tests.test_app import AppTest, FakeEngine, FakeLiveness  # noqa: E402

PASSWORD = "a-long-password"


class AuthTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "test.db")
        create_user(self.db, "Boss@Example.org", PASSWORD, "admin")
        create_user(self.db, "staff@example.org", PASSWORD, "staff")
        app = create_app(FakeEngine(), self.db, FakeLiveness(), Path(folder.name) / "live")
        self.client = app.test_client()

    def login(self, email, password=PASSWORD):
        page = self.client.get("/login").get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        return self.client.post(
            "/login", data={"csrf": token, "email": email, "password": password})

    def test_nothing_is_open_without_signing_in(self):
        for url in ("/", "/log", "/log.csv", "/people", "/alerts", "/alerts/1.jpg", "/users"):
            reply = self.client.get(url)
            self.assertEqual((reply.status_code, reply.location), (302, "/login"), url)
        for url in ("/api/recognize", "/api/enrol", "/api/session/finish", "/api/users"):
            self.assertEqual(self.client.post(url, json={}).status_code, 401, url)

    def test_staff_cannot_do_admin_work(self):
        self.assertEqual(self.login("staff@example.org").status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/people").status_code, 200)
        for url in ("/enrol", "/users", "/liveness"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post("/api/users", json={}).status_code, 403)
        self.assertEqual(self.client.delete("/api/people/1", json={}).status_code, 403)

    def test_admin_adds_and_removes_accounts_but_not_their_own(self):
        self.login("boss@example.org")
        self.assertEqual(self.client.get("/users").status_code, 200)
        new = {"email": "new@example.org", "password": PASSWORD, "role": "staff"}
        self.assertEqual(self.client.post("/api/users", json=new).status_code, 200)
        self.assertEqual(self.client.post("/api/users", json=new).status_code, 400)
        short = {**new, "email": "b@example.org", "password": "short"}
        self.assertEqual(self.client.post("/api/users", json=short).status_code, 400)
        ids = {u["email"]: u["id"] for u in self.db.users()}
        gone = self.client.delete(f"/api/users/{ids['new@example.org']}", json={})
        self.assertEqual(gone.status_code, 200)
        own = self.client.delete(f"/api/users/{ids['boss@example.org']}", json={})
        self.assertEqual(own.status_code, 400)

    def test_wrong_passwords_lock_for_a_while(self):
        for _ in range(5):
            self.assertIn("Wrong", self.login("boss@example.org", "nope").get_data(as_text=True))
        self.assertIn("Too many", self.login("boss@example.org").get_data(as_text=True))

    def test_forged_form_is_rejected_and_removed_user_is_signed_out(self):
        reply = self.client.post(
            "/login", data={"email": "boss@example.org", "password": PASSWORD})
        self.assertEqual((reply.status_code, reply.location), (302, "/login?expired=1"))
        self.assertEqual(self.client.get("/").location, "/login")       # not signed in
        self.assertIn("had expired", self.client.get(reply.location).get_data(as_text=True))
        self.assertEqual(self.login("boss@example.org").location, "/")  # retry works
        self.client.post("/logout")                                    # forged sign-out
        self.assertEqual(self.client.get("/").status_code, 200)
        with self.client.session_transaction() as session:
            session.clear()
        self.login("staff@example.org")
        self.db.delete_user(self.db.user_by_email("staff@example.org")["id"])
        self.assertEqual(self.client.get("/").status_code, 302)


class MongoAppTest(AppTest):
    """Every app test again, on the online storage."""

    def make_database(self, folder):
        self.mongo = mongomock.MongoClient()["test"]
        return MongoDatabase(self.mongo, Fernet.generate_key())

    def test_face_data_is_encrypted(self):
        self.enrol()
        stored = self.mongo.people.find_one()["vectors"][0]
        self.assertTrue(bytes(stored).startswith(b"gAAAA"))


del AppTest  # imported only to be extended; do not run it twice

if __name__ == "__main__":
    unittest.main()
