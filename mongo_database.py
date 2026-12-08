"""The same storage as database.py, in MongoDB, for the online version.

Face embeddings and alert snapshots are encrypted before they leave the server.
"""
import threading

import numpy as np
from cryptography.fernet import Fernet
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from database import Duplicate, stamp


def connect(uri):
    return MongoClient(uri, serverSelectionTimeoutMS=15000)["face_monitor"]


class MongoDatabase:
    def __init__(self, db, data_key):
        self.db = db
        self.fernet = Fernet(data_key)
        self.db.people.create_index("code", unique=True)
        self.db.users.create_index("email", unique=True)
        self.db.attendance.create_index(
            [("session_id", ASCENDING), ("person_id", ASCENDING)], unique=True)
        self._known = None       # (ids, names, matrix), so each frame is quick
        self._lock = threading.Lock()

    def _next_id(self, name):
        return self.db.counters.find_one_and_update(
            {"_id": name}, {"$inc": {"value": 1}},
            upsert=True, return_document=ReturnDocument.AFTER)["value"]

    @staticmethod
    def _row(doc):
        if doc:
            doc["id"] = doc.pop("_id")
        return doc

    def _insert(self, name, doc):
        doc["_id"] = self._next_id(name)
        try:
            self.db[name].insert_one(doc)
        except DuplicateKeyError:
            raise Duplicate()
        return doc["_id"]

    # Accounts

    def add_user(self, email, password_hash, role):
        return self._insert(
            "users", {"email": email, "password_hash": password_hash, "role": role})

    def user_by_email(self, email):
        return self._row(self.db.users.find_one({"email": email}))

    def user_by_id(self, user_id):
        return self._row(self.db.users.find_one({"_id": user_id}))

    def users(self):
        return [self._row(u) for u in self.db.users.find().sort("email")]

    def delete_user(self, user_id):
        return self.db.users.delete_one({"_id": user_id}).deleted_count > 0

    # People

    def add_person(self, name, code, vectors):
        encrypted = [self.fernet.encrypt(np.asarray(v, np.float32).tobytes()) for v in vectors]
        person_id = self._insert("people", {
            "name": name, "code": code, "created_at": stamp(), "vectors": encrypted})
        self._known = None
        return person_id

    def delete_person(self, person_id):
        deleted = self.db.people.delete_one({"_id": person_id}).deleted_count > 0
        self.db.attendance.delete_many({"person_id": person_id})
        self.db.alerts.delete_many({"person_id": person_id})
        self._known = None
        return deleted

    def people(self):
        return [{"id": p["_id"], "name": p["name"], "code": p["code"],
                 "created_at": p["created_at"], "photos": len(p["vectors"])}
                for p in self.db.people.find().sort("name")]

    def best_match(self, vector):
        with self._lock:
            if self._known is None:
                ids, names, rows = [], [], []
                for person in self.db.people.find():
                    for token in person["vectors"]:
                        ids.append(person["_id"])
                        names.append(person["name"])
                        rows.append(np.frombuffer(self.fernet.decrypt(token), np.float32))
                self._known = (ids, names, np.stack(rows) if rows else None)
            ids, names, matrix = self._known
        if matrix is None:
            return None
        scores = matrix @ np.asarray(vector, np.float32)
        best = int(np.argmax(scores))
        return ids[best], names[best], float(scores[best])

    # Attendance sessions

    def open_session(self):
        return self._row(self.db.sessions.find_one(
            {"ended_at": None}, sort=[("_id", DESCENDING)]))

    def start_session(self, when=None):
        current = self.open_session()
        if current:
            return current["id"]
        return self._insert("sessions", {"started_at": stamp(when), "ended_at": None})

    def finish_session(self, when=None):
        self.db.sessions.update_many({"ended_at": None}, {"$set": {"ended_at": stamp(when)}})
        used = self.db.attendance.distinct("session_id")
        self.db.sessions.delete_many({"ended_at": {"$ne": None}, "_id": {"$nin": used}})

    def mark_present(self, person_id, score, when=None):
        current = self.open_session()
        if not current:
            return None
        time = stamp(when)[11:]
        result = self.db.attendance.update_one(
            {"session_id": current["id"], "person_id": person_id},
            {"$setOnInsert": {"first_seen": time},
             "$set": {"last_seen": time}, "$max": {"score": float(score)}},
            upsert=True)
        return result.upserted_id is not None

    def session_rows(self, session_id):
        marks = list(self.db.attendance.find({"session_id": session_id}).sort("first_seen"))
        people = {p["_id"]: p for p in self.db.people.find(
            {"_id": {"$in": [m["person_id"] for m in marks]}}, {"name": 1, "code": 1})}
        return [{"code": people[m["person_id"]]["code"], "name": people[m["person_id"]]["name"],
                 "first_seen": m["first_seen"], "last_seen": m["last_seen"], "score": m["score"]}
                for m in marks if m["person_id"] in people]

    def sessions_on(self, day):
        return [self._row(s) for s in self.db.sessions.find(
            {"started_at": {"$regex": f"^{day}"}}).sort("started_at")]

    # Alerts

    def add_alert(self, kind, image, person_id=None, keep=200, when=None):
        self._insert("alerts", {"created_at": stamp(when), "kind": kind,
                                "person_id": person_id, "image": self.fernet.encrypt(image)})
        old = [a["_id"] for a in self.db.alerts.find({}, {"_id": 1})
               .sort("_id", DESCENDING).skip(keep)]
        if old:
            self.db.alerts.delete_many({"_id": {"$in": old}})

    def alerts(self):
        names = {p["_id"]: p["name"] for p in self.db.people.find({}, {"name": 1})}
        return [{"id": a["_id"], "created_at": a["created_at"], "kind": a["kind"],
                 "name": names.get(a["person_id"])}
                for a in self.db.alerts.find({}, {"image": 0}).sort("_id", DESCENDING)]

    def alert_image(self, alert_id):
        row = self.db.alerts.find_one({"_id": alert_id})
        return self.fernet.decrypt(row["image"]) if row else None

    def alerts_on(self, day):
        return self.db.alerts.count_documents({"created_at": {"$regex": f"^{day}"}})

    def delete_alerts(self, alert_id=None):
        query = {} if alert_id is None else {"_id": alert_id}
        return self.db.alerts.delete_many(query).deleted_count
