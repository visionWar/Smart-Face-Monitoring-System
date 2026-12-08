"""Smart Face Monitor web app. Run: python app.py"""
import argparse
import base64
import binascii
import csv
import io
import os
import re
import secrets
import shutil
import time
from collections import defaultdict, deque
from datetime import date, datetime

import cv2
import numpy as np
from flask import Flask, Response, abort, g, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

import config
from alerts import AlertGate, snapshot
from auth import create_user, init_auth
from database import Database, Duplicate
from engine import FaceEngine, sharpness
from liveness import Liveness, liveness_crop, model_path


class BadInput(ValueError):
    pass


def decode_image(data_url):
    if not isinstance(data_url, str) or "," not in data_url:
        raise BadInput("Invalid image.")
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except binascii.Error:
        raise BadInput("Invalid image.")
    if not raw:
        raise BadInput("Invalid image.")
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise BadInput("Invalid image.")
    return image


def parse_day(text):
    if not text:
        return date.today().isoformat()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return date.today().isoformat()


def safe_cell(value):
    """Stop spreadsheet programs from running a name as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def cloud_database():
    from cloud import download_models
    from mongo_database import MongoDatabase, connect

    missing = [n for n in ("SECRET_KEY", "DATA_KEY") if not os.environ.get(n)]
    if missing:
        raise RuntimeError(f"Set these environment variables: {', '.join(missing)}")
    mongo = connect(config.MONGODB_URI)
    download_models(mongo)
    db = MongoDatabase(mongo, os.environ["DATA_KEY"])
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if email and password and not db.users():
        create_user(db, email, password, "admin")      # first start only
    return db


def local_secret():
    """A random key kept on this computer, so sign-ins survive a restart."""
    path = config.DATA_DIR / "secret.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(48))
    return path.read_text()


def create_app(engine=None, db=None, liveness="auto", collect_dir=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
    # Rejects requests addressed to any other host name (DNS rebinding).
    hosts = ["localhost", "127.0.0.1"]
    # Render sets the first; ALLOWED_HOSTS is for a custom domain.
    for name in ("RENDER_EXTERNAL_HOSTNAME", "ALLOWED_HOSTS"):
        hosts += [h.strip() for h in os.environ.get(name, "").split(",") if h.strip()]
    app.config["TRUSTED_HOSTS"] = hosts
    if config.CLOUD:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    db = db or (cloud_database() if config.CLOUD else Database(config.DB_PATH))
    engine = engine or FaceEngine()
    collect_dir = collect_dir or config.LIVENESS_DATA
    if liveness == "auto":
        liveness = Liveness() if model_path().exists() else None
    sightings = defaultdict(deque)   # person_id -> times of recent matches
    gate = AlertGate()
    init_auth(app, db, os.environ.get("SECRET_KEY") or local_secret(), config.CLOUD)

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.before_request
    def collection_is_local_only():
        # The online server has no lasting disk and cannot train.
        if config.CLOUD and request.endpoint and request.endpoint.startswith("liveness_"):
            abort(404)

    @app.context_processor
    def nav_counts():
        count = db.alerts_on(date.today().isoformat()) if g.get("user") else 0
        return {"alerts_today": count, "cloud": config.CLOUD}

    def json_body():
        # Requiring JSON means other websites cannot submit to these routes.
        body = request.get_json(silent=True) if request.is_json else None
        if not isinstance(body, dict):
            raise BadInput("Expected a JSON request.")
        return body

    @app.errorhandler(BadInput)
    def bad_input(error):
        return jsonify(error=str(error)), 400

    @app.get("/")
    def live():
        return render_template("live.html", page="live", liveness=liveness is not None)

    @app.get("/enrol")
    def enrol_page():
        return render_template(
            "enrol.html", page="enrol",
            min_photos=config.ENROL_MIN_PHOTOS, max_photos=config.ENROL_MAX_PHOTOS,
        )

    @app.get("/people")
    def people_page():
        return render_template("people.html", page="people", people=db.people())

    @app.get("/log")
    def log_page():
        day = parse_day(request.args.get("day"))
        sessions = [(s, db.session_rows(s["id"])) for s in db.sessions_on(day)]
        return render_template("log.html", page="log", day=day, sessions=sessions)

    @app.get("/log.csv")
    def log_csv():
        day = parse_day(request.args.get("day"))
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            ["Session", "ID", "Name", "Date", "First seen", "Last seen", "Best score"])
        for number, session in enumerate(db.sessions_on(day), 1):
            for row in db.session_rows(session["id"]):
                writer.writerow([number, safe_cell(row["code"]), safe_cell(row["name"]), day,
                                 row["first_seen"], row["last_seen"], f"{row['score']:.2f}"])
        return Response(out.getvalue(), mimetype="text/csv", headers={
            "Content-Disposition": f"attachment; filename=attendance-{day}.csv"
        })

    def session_state():
        current = db.open_session()
        return jsonify(
            started_at=current["started_at"] if current else None,
            present=[dict(r) for r in db.session_rows(current["id"])] if current else [],
            enrolled=len(db.people()),
            alerts_today=db.alerts_on(date.today().isoformat()),
        )

    @app.get("/api/session")
    def session_get():
        return session_state()

    @app.post("/api/session/start")
    def session_start():
        json_body()
        db.start_session()
        return session_state()

    @app.post("/api/session/finish")
    def session_finish():
        json_body()
        db.finish_session()
        sightings.clear()
        return session_state()

    @app.get("/alerts")
    def alerts_page():
        return render_template("alerts.html", page="alerts", alerts=db.alerts())

    @app.get("/alerts/<int:alert_id>.jpg")
    def alert_picture(alert_id):
        data = db.alert_image(alert_id)
        if data is None:
            return jsonify(error="Not found."), 404
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.delete("/api/alerts")
    def alerts_clear():
        json_body()
        db.delete_alerts()
        return jsonify(ok=True)

    @app.delete("/api/alerts/<int:alert_id>")
    def alert_delete(alert_id):
        json_body()
        if not db.delete_alerts(alert_id):
            return jsonify(error="Not found."), 404
        return jsonify(ok=True)

    @app.post("/api/enrol")
    def enrol():
        body = json_body()
        name = str(body.get("name", "")).strip()
        code = str(body.get("code", "")).strip()
        images = body.get("images")
        if not 1 <= len(name) <= 80 or not 1 <= len(code) <= 30:
            raise BadInput("Enter a name and an ID.")
        if body.get("consent") is not True:
            raise BadInput("The person must agree before their face is saved.")
        if not isinstance(images, list) or not (
                config.ENROL_MIN_PHOTOS <= len(images) <= config.ENROL_MAX_PHOTOS):
            raise BadInput(f"Take {config.ENROL_MIN_PHOTOS} to {config.ENROL_MAX_PHOTOS} photos.")

        vectors = []
        for number, data_url in enumerate(images, 1):
            image = decode_image(data_url)
            faces = engine.detect(image)
            if len(faces) != 1:
                raise BadInput(f"Photo {number}: exactly one face must be visible.")
            x, y, w, h = faces[0].box
            if min(w, h) < config.MIN_FACE_PIXELS:
                raise BadInput(f"Photo {number}: move closer to the camera.")
            if sharpness(image[y:y + h, x:x + w]) < config.MIN_SHARPNESS:
                raise BadInput(f"Photo {number}: too blurry. Hold still in good light.")
            vectors.append(engine.embed(image, faces[0]))

        for vector in vectors:
            if float(vector @ vectors[0]) < config.MATCH_THRESHOLD:
                raise BadInput("The photos do not look like the same person. Retake them.")
            match = db.best_match(vector)
            if match and match[2] >= config.MATCH_THRESHOLD:
                raise BadInput(f"This face is already enrolled as {match[1]}.")

        try:
            db.add_person(name, code, vectors)
        except Duplicate:
            raise BadInput("That ID is already in use.")
        return jsonify(ok=True, name=name)

    @app.post("/api/recognize")
    def recognize():
        image = decode_image(json_body().get("image"))
        now = time.monotonic()
        results = []
        for face in engine.detect(image):
            result = {"box": face.box, "name": None, "status": "unknown"}
            results.append(result)
            if min(face.box[2:]) < config.MIN_FACE_PIXELS:
                result["status"] = "too_far"
                continue
            vector = engine.embed(image, face)
            match = db.best_match(vector)
            if not match or match[2] < config.MATCH_THRESHOLD:
                if gate.unknown(vector, now):
                    db.add_alert("unknown", snapshot(image, face.box), keep=config.ALERT_KEEP)
                    result["alert"] = True
                continue
            person_id, name, score = match
            seen = sightings[person_id]
            if liveness and liveness.real_score(image, face.box) < config.LIVENESS_THRESHOLD:
                seen.clear()       # the real frames must be consecutive
                result["status"] = "spoof"
                if gate.spoof(person_id, now):
                    db.add_alert("spoof", snapshot(image, face.box), person_id,
                                 keep=config.ALERT_KEEP)
                    result["alert"] = True
                continue
            gate.real(person_id)
            seen.append(now)
            while seen and now - seen[0] > config.CONFIRM_WINDOW_SECONDS:
                seen.popleft()
            result.update(name=name, score=round(score, 2), status="checking")
            if len(seen) >= config.CONFIRM_FRAMES:
                marked = db.mark_present(person_id, score)
                if marked is not None:     # None: attendance has been finished
                    result["status"] = "present"
                    result["new"] = marked
        return jsonify(faces=results, width=image.shape[1], height=image.shape[0])

    @app.delete("/api/people/<int:person_id>")
    def delete_person(person_id):
        json_body()
        if not db.delete_person(person_id):
            return jsonify(error="Person not found."), 404
        sightings.pop(person_id, None)
        return jsonify(ok=True)

    def collected():
        summary = {}
        for label in config.LIVENESS_LABELS:
            folder = collect_dir / label
            summary[label] = {
                "sessions": sum(1 for s in folder.glob("*") if any(s.glob("*.jpg"))),
                "images": sum(1 for _ in folder.glob("*/*.jpg")),
            }
        return summary

    @app.get("/liveness")
    def liveness_page():
        return render_template("liveness.html", page="liveness")

    @app.get("/api/liveness/data")
    def liveness_summary():
        return jsonify(collected())

    @app.post("/api/liveness/data")
    def liveness_collect():
        body = json_body()
        label, session = body.get("label"), str(body.get("session", ""))
        # Both become folder names, so only exact known values are allowed.
        if label not in config.LIVENESS_LABELS or not re.fullmatch(r"[0-9]{10,16}", session):
            raise BadInput("Invalid label or session.")
        image = decode_image(body.get("image"))
        faces = engine.detect(image)
        if len(faces) != 1 or min(faces[0].box[2:]) < config.MIN_FACE_PIXELS:
            return jsonify(saved=False, faces=len(faces))
        folder = collect_dir / label / session
        folder.mkdir(parents=True, exist_ok=True)
        number = sum(1 for _ in folder.glob("*.jpg")) + 1
        ok, data = cv2.imencode(".jpg", liveness_crop(image, faces[0].box))
        (folder / f"{number:04d}.jpg").write_bytes(data.tobytes())
        return jsonify(saved=True, faces=1)

    @app.delete("/api/liveness/data")
    def liveness_delete():
        json_body()
        for label in config.LIVENESS_LABELS:
            shutil.rmtree(collect_dir / label, ignore_errors=True)
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    # 127.0.0.1 only: there is no login yet, so do not expose this to a network.
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5000)
    create_app().run(host="127.0.0.1", port=parser.parse_args().port, debug=False)
