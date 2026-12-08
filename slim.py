"""Run the converted models with OpenCV alone, without TensorFlow."""
import cv2
import numpy as np


class SlimNet:
    def __init__(self, path):
        self._net = cv2.dnn.readNetFromTFLite(str(path))

    def run(self, image):
        """image: height x width x 3 floats. Returns the output as a flat array."""
        self._net.setInput(np.ascontiguousarray(image.transpose(2, 0, 1)[None]))
        return self._net.forward().ravel().copy()


def face_input(crop, size=160):
    """Same preparation DeepFace uses: fit inside a square, pad, scale to 0..1."""
    height, width = crop.shape[:2]
    factor = min(size / height, size / width)
    resized = cv2.resize(crop, (int(width * factor), int(height * factor)))
    extra_h, extra_w = size - resized.shape[0], size - resized.shape[1]
    padded = np.pad(resized, ((extra_h // 2, extra_h - extra_h // 2),
                              (extra_w // 2, extra_w - extra_w // 2), (0, 0)))
    return padded.astype(np.float32) / 255
