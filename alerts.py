"""Decides when a stranger or a spoof attempt is worth one alert."""
import threading

import cv2

import config


def snapshot(image, box):
    """JPEG of the face and a little around it, not the whole room."""
    x, y, w, h = box
    pad_x, pad_y = w // 2, h // 2
    crop = image[max(y - pad_y, 0):y + h + pad_y, max(x - pad_x, 0):x + w + pad_x]
    return cv2.imencode(".jpg", crop)[1].tobytes()


class AlertGate:
    """An alert needs several frames, then stays quiet for the cooldown."""

    def __init__(self):
        self._strangers = []     # {"vector", "times", "alerted"}
        self._spoofs = {}        # person_id -> same shape without a vector
        self._lock = threading.Lock()

    def unknown(self, vector, now):
        with self._lock:
            self._strangers = [
                s for s in self._strangers
                if now - s["times"][-1] <= config.ALERT_COOLDOWN_SECONDS]
            for track in self._strangers:
                if float(track["vector"] @ vector) >= config.ALERT_SAME_STRANGER:
                    break
            else:
                track = {"vector": vector, "times": [], "alerted": None}
                self._strangers.append(track)
            return self._due(track, now)

    def spoof(self, person_id, now):
        with self._lock:
            track = self._spoofs.setdefault(person_id, {"times": [], "alerted": None})
            return self._due(track, now)

    def real(self, person_id):
        """A real frame breaks a run of spoof frames."""
        with self._lock:
            if person_id in self._spoofs:
                self._spoofs[person_id]["times"] = []

    @staticmethod
    def _due(track, now):
        track["times"] = [
            t for t in track["times"] if now - t <= config.CONFIRM_WINDOW_SECONDS] + [now]
        if len(track["times"]) < config.CONFIRM_FRAMES:
            return False
        if track["alerted"] is not None and now - track["alerted"] < config.ALERT_COOLDOWN_SECONDS:
            return False
        track["alerted"] = now
        return True
