"""Reading and checking the pictures a browser sends."""
import base64
import binascii

import cv2
import numpy as np

import config
from engine import sharpness


class BadInput(ValueError):
    pass


def image_bytes(data_url):
    if not isinstance(data_url, str) or "," not in data_url:
        raise BadInput("Invalid image.")
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except binascii.Error:
        raise BadInput("Invalid image.")
    if not raw:
        raise BadInput("Invalid image.")
    return raw


def decode_image(data_url):
    image = cv2.imdecode(np.frombuffer(image_bytes(data_url), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise BadInput("Invalid image.")
    return image


def face_vectors(engine, images, need=None):
    """Embeddings for enrolment photos of one person, or BadInput saying why not.

    By default every photo must be good. With `need`, bad photos are skipped as
    long as that many good ones remain.
    """
    if not isinstance(images, list) or not (
            config.ENROL_MIN_PHOTOS <= len(images) <= config.ENROL_MAX_PHOTOS):
        raise BadInput(f"Take {config.ENROL_MIN_PHOTOS} to {config.ENROL_MAX_PHOTOS} photos.")
    need = need or len(images)
    vectors, problems = [], []
    for number, image in enumerate(images, 1):
        faces = engine.detect(image)
        if len(faces) != 1:
            problems.append(f"Photo {number}: exactly one face must be visible.")
            continue
        x, y, w, h = faces[0].box
        if min(w, h) < config.MIN_FACE_PIXELS:
            problems.append(f"Photo {number}: move closer to the camera.")
        elif sharpness(image[y:y + h, x:x + w]) < config.MIN_SHARPNESS:
            problems.append(f"Photo {number}: too blurry. Hold still in good light.")
        else:
            vectors.append(engine.embed(image, faces[0]))
    if len(vectors) >= need:
        alike = [v for v in vectors if float(v @ vectors[0]) >= config.MATCH_THRESHOLD]
        if len(alike) >= need:
            return alike
        problems.append("The photos do not look like the same person. Retake them.")
    raise BadInput(problems[0])
