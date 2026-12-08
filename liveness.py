"""Real face or photo? Shared by data collection, training and the live app."""
import threading

import cv2
import numpy as np

import config
from slim import SlimNet


def liveness_crop(image, box):
    """Square crop with room around the face, so phone and paper edges show."""
    x, y, w, h = box
    side = int(max(w, h) * config.LIVENESS_CROP_SCALE)
    left = x + w // 2 - side // 2
    top = y + h // 2 - side // 2
    # Repeat the border pixels where the square goes outside the picture.
    padded = cv2.copyMakeBorder(image, side, side, side, side, cv2.BORDER_REPLICATE)
    crop = padded[top + side:top + 2 * side, left + side:left + 2 * side]
    return cv2.resize(crop, (config.LIVENESS_SIZE, config.LIVENESS_SIZE))


def to_input(crop):
    """The network is trained on RGB; OpenCV gives BGR."""
    return cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32)


def model_path():
    return config.SLIM_DIR / "liveness.tflite" if config.SLIM else config.LIVENESS_MODEL


class Liveness:
    def __init__(self, path=None):
        path = path or model_path()
        self._slim = path.suffix == ".tflite"
        if self._slim:
            self._model = SlimNet(path)
        else:
            import tf_keras

            self._model = tf_keras.models.load_model(path, compile=False)
        self._lock = threading.Lock()

    def real_score(self, image, box):
        """0 means certainly a photo or screen, 1 means certainly a real face."""
        prepared = to_input(liveness_crop(image, box))
        with self._lock:
            if self._slim:
                return float(self._model.run(prepared)[0])
            return float(self._model(prepared[None], training=False).numpy()[0, 0])
