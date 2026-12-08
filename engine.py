"""Face detection (YuNet) and face embeddings (FaceNet512)."""
import math
import threading
from dataclasses import dataclass

import cv2
import numpy as np

import config
from slim import SlimNet, face_input


@dataclass
class Face:
    box: tuple          # (x, y, width, height) in pixels of the input image
    right_eye: tuple    # the person's right eye (left side of the picture)
    left_eye: tuple
    confidence: float


def align_crop(image, face, margin=0.1):
    """Rotate so the eyes are level, then crop the face."""
    (rx, ry), (lx, ly) = face.right_eye, face.left_eye
    angle = math.degrees(math.atan2(ly - ry, lx - rx))
    x, y, w, h = face.box
    centre = (x + w / 2, y + h / 2)
    matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
    rotated = cv2.warpAffine(image, matrix, (image.shape[1], image.shape[0]))

    pad_x, pad_y = int(w * margin), int(h * margin)
    top, left = max(y - pad_y, 0), max(x - pad_x, 0)
    return rotated[top:y + h + pad_y, left:x + w + pad_x]


def sharpness(image):
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    grey = cv2.resize(grey, (160, 160))
    return float(cv2.Laplacian(grey, cv2.CV_64F).var())


def normalise(vector):
    vector = np.asarray(vector, dtype=np.float32)
    length = np.linalg.norm(vector)
    return vector / length if length else vector


class FaceEngine:
    def __init__(self):
        detector = config.SLIM_DIR / config.YUNET_PATH.name if config.SLIM else config.YUNET_PATH
        if not detector.exists():
            raise FileNotFoundError("Model missing. Run: python setup_models.py")
        self._detector = cv2.FaceDetectorYN.create(
            str(detector), "", (320, 320), config.DETECTION_CONFIDENCE
        )
        self._slim = None
        if config.SLIM:
            self._slim = SlimNet(config.SLIM_DIR / "facenet.tflite")
        else:
            from deepface import DeepFace

            self._deepface = DeepFace
            DeepFace.build_model(config.EMBEDDING_MODEL)
        # Neither model is safe to call from two requests at once.
        self._lock = threading.Lock()

    def detect(self, image):
        height, width = image.shape[:2]
        with self._lock:
            self._detector.setInputSize((width, height))
            _, rows = self._detector.detect(image)
        faces = []
        for row in rows if rows is not None else []:
            x, y, w, h = (int(v) for v in row[:4])
            x, y = max(x, 0), max(y, 0)
            w, h = min(w, width - x), min(h, height - y)
            if w <= 0 or h <= 0:
                continue
            faces.append(Face(
                box=(x, y, w, h),
                right_eye=(float(row[4]), float(row[5])),
                left_eye=(float(row[6]), float(row[7])),
                confidence=float(row[14]),
            ))
        return faces

    def embed(self, image, face):
        """Return a unit-length 512-number description of one face."""
        crop = align_crop(image, face)
        with self._lock:
            if self._slim:
                return normalise(self._slim.run(face_input(crop)))
            result = self._deepface.represent(
                crop,
                model_name=config.EMBEDDING_MODEL,
                detector_backend="skip",
                enforce_detection=False,
            )
        return normalise(result[0]["embedding"])
