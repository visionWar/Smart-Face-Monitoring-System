"""Public "Try demo": a visitor tests the system with their own face.

Nothing here touches the database. A visitor's face numbers are held in memory
only, are visible to that visitor only, and are dropped when they leave or after
a few minutes. The limits stop visitors from tying up a small server.
"""
import secrets
import threading
import time

from flask import jsonify, redirect, render_template, request, session, url_for

import config
from photos import BadInput, decode_image, face_vectors, image_bytes

PUBLIC_ENDPOINTS = {
    "demo_start", "demo_page", "demo_enrol", "demo_recognize", "demo_end",
}


def jpeg_size(data):
    """(width, height) from a JPEG's header, without unpacking the picture."""
    if data[:2] != b"\xff\xd8":
        return None
    position = 2
    while position + 9 < len(data) and data[position] == 0xFF:
        marker = data[position + 1]
        length = int.from_bytes(data[position + 2:position + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(data[position + 5:position + 7], "big")
            width = int.from_bytes(data[position + 7:position + 9], "big")
            return width, height
        position += 2 + length
    return None


def small_image(data_url):
    """Strangers may only send ordinary webcam frames."""
    if not isinstance(data_url, str) or len(data_url) > config.DEMO_MAX_UPLOAD:
        raise BadInput("Picture is too large.")
    size = jpeg_size(image_bytes(data_url))
    if not size or size[0] > 1280 or size[1] > 960:
        raise BadInput("Send a webcam-sized JPEG picture.")
    return decode_image(data_url)


class Visitors:
    def __init__(self):
        self._all = {}               # token -> dict
        self.lock = threading.Lock()

    def _expire(self, now):
        for token, visitor in list(self._all.items()):
            if now - visitor["created"] > config.DEMO_SECONDS:
                del self._all[token]

    def add(self, address):
        now = time.monotonic()
        with self.lock:
            self._expire(now)
            mine = [t for t, v in self._all.items() if v["address"] == address]
            if len(mine) >= 3:       # one visitor cannot fill every place
                del self._all[mine[0]]
            if len(self._all) >= config.DEMO_MAX_VISITORS:
                return None
            token = secrets.token_urlsafe(24)
            self._all[token] = {"address": address, "created": now, "vectors": None,
                                "name": "", "frames": 0, "last": 0.0, "streak": 0}
        return token

    def get(self, token):
        with self.lock:
            self._expire(time.monotonic())
            return self._all.get(token)

    def remove(self, token):
        with self.lock:
            self._all.pop(token, None)

    def __len__(self):
        return len(self._all)


def init_demo(app, engine, liveness, form_is_current):
    visitors = Visitors()
    app.extensions["demo_visitors"] = visitors

    def current():
        visitor = visitors.get(session.get("demo", ""))
        if not visitor:
            raise BadInput("The demo has ended. Start it again from the sign-in page.")
        return visitor

    def body():
        data = request.get_json(silent=True) if request.is_json else None
        if not isinstance(data, dict):
            raise BadInput("Expected a JSON request.")
        return data

    @app.post("/demo/start")
    def demo_start():
        if not form_is_current():
            return redirect(url_for("login", expired=1))
        visitors.remove(session.get("demo", ""))
        token = visitors.add(request.remote_addr)
        if not token:
            return redirect(url_for("login", busy=1))
        session["demo"] = token
        return redirect(url_for("demo_page"))

    @app.get("/demo")
    def demo_page():
        if not visitors.get(session.get("demo", "")):
            return redirect(url_for("login"))
        return render_template("demo.html", minutes=config.DEMO_SECONDS // 60,
                               photos=config.DEMO_PHOTOS,
                               liveness=liveness is not None)

    @app.post("/demo/api/enrol")
    def demo_enrol():
        visitor = current()
        data = body()
        name = str(data.get("name", "")).strip()[:40] or "Visitor"
        if data.get("consent") is not True:
            raise BadInput("Tick the box to agree first.")
        images = data.get("images")
        if not isinstance(images, list) or len(images) != config.DEMO_PHOTOS:
            raise BadInput(f"Take {config.DEMO_PHOTOS} photos.")
        try:
            vectors = face_vectors(
                engine, [small_image(i) for i in images], need=config.DEMO_PHOTOS_NEEDED)
        except BadInput as error:
            app.logger.warning("demo photos rejected: %s", error)
            raise
        visitor.update(vectors=vectors, name=name, streak=0)
        return jsonify(ok=True, name=name)

    @app.post("/demo/api/recognize")
    def demo_recognize():
        visitor = current()
        data = body()
        if visitor["vectors"] is None:
            raise BadInput("Take your photos first.")
        now = time.monotonic()
        if now - visitor["last"] < config.DEMO_FRAME_GAP:
            return jsonify(error="Too fast."), 429
        visitor["last"] = now
        visitor["frames"] += 1
        if visitor["frames"] > config.DEMO_MAX_FRAMES:
            visitors.remove(session.get("demo", ""))
            raise BadInput("The demo has ended. Start it again from the sign-in page.")

        image = small_image(data.get("image"))
        # At most two faces, the largest first, to keep each frame cheap.
        faces = sorted(engine.detect(image), key=lambda f: -f.box[2] * f.box[3])[:2]
        results, verified = [], False
        for face in faces:
            result = {"box": face.box, "name": None, "status": "unknown"}
            results.append(result)
            if min(face.box[2:]) < config.MIN_FACE_PIXELS:
                result["status"] = "too_far"
                continue
            vector = engine.embed(image, face)
            score = max(float(v @ vector) for v in visitor["vectors"])
            if score < config.MATCH_THRESHOLD:
                continue
            if liveness and liveness.real_score(image, face.box) < config.LIVENESS_THRESHOLD:
                result["status"] = "spoof"
                continue
            verified = True
            visitor["streak"] += 1
            done = visitor["streak"] >= config.CONFIRM_FRAMES
            result.update(name=visitor["name"], score=round(score, 2),
                          status="present" if done else "checking")
        if not verified:
            visitor["streak"] = 0
        return jsonify(faces=results, width=image.shape[1], height=image.shape[0])

    @app.post("/demo/api/end")
    def demo_end():
        body()
        visitors.remove(session.pop("demo", ""))
        return jsonify(ok=True)
