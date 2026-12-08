import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from liveness import liveness_crop  # noqa: E402
from train_liveness import error_rates, split_sessions  # noqa: E402


class LivenessTest(unittest.TestCase):
    def test_crop_size_even_at_the_picture_edge(self):
        image = np.zeros((480, 640, 3), np.uint8)
        for box in ((0, 0, 100, 120), (560, 380, 80, 100), (200, 100, 400, 380)):
            crop = liveness_crop(image, box)
            self.assertEqual(crop.shape, (config.LIVENESS_SIZE, config.LIVENESS_SIZE, 3))

    def test_a_session_is_never_in_both_train_and_test(self):
        groups = {
            kind: [[f"{kind}/{s}/{i}" for i in range(5)] for s in range(4)]
            for kind in ("real", "spoof")
        }
        train, test = split_sessions(groups)
        session = lambda item: item[0].rsplit("/", 1)[0]
        self.assertFalse({session(i) for i in train} & {session(i) for i in test})
        for part in (train, test):
            self.assertEqual({target for _, target in part}, {0, 1})

    def test_error_rates(self):
        rates = error_rates([0.9, 0.2, 0.8, 0.1], [1, 1, 0, 0], 0.5)
        self.assertEqual(rates, {"accuracy": 0.5, "spoofs_accepted": 0.5, "real_rejected": 0.5})


if __name__ == "__main__":
    unittest.main()
