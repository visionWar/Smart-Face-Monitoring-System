"""Train the real-face-or-photo CNN on the images from the Liveness page.

Run: python train_liveness.py

Whole recording sessions are held back for testing. Frames from one recording
look almost the same, so mixing them would make the accuracy look far too good.
"""
import argparse
import json
import random

import cv2
import numpy as np

import config  # sets the TensorFlow environment before it is imported
from liveness import to_input

MIN_SESSIONS = 2
MIN_IMAGES = 50
SEED = 7


def find_sessions(data_dir):
    """Return {"real": [session, ...], "spoof": [...]}, each a list of image paths."""
    groups = {"real": [], "spoof": []}
    for label in config.LIVENESS_LABELS:
        for folder in sorted((data_dir / label).glob("*")):
            images = sorted(folder.glob("*.jpg"))
            if images:
                groups["real" if label == "real" else "spoof"].append(images)
    return groups


def split_sessions(groups, seed=SEED):
    """Hold back about a quarter of the sessions, at least one, per group."""
    rng = random.Random(seed)
    train, test = [], []
    for name, sessions in groups.items():
        target = 1 if name == "real" else 0
        shuffled = sessions[:]
        rng.shuffle(shuffled)
        held = max(1, round(len(shuffled) * 0.25))
        test += [(path, target) for s in shuffled[:held] for path in s]
        train += [(path, target) for s in shuffled[held:] for path in s]
    return train, test


def load(items):
    images = np.stack([to_input(cv2.imread(str(path))) for path, _ in items])
    return images, np.array([target for _, target in items], np.float32)


def build_model(weights):
    import tf_keras as keras
    from tf_keras import layers

    size = (config.LIVENESS_SIZE, config.LIVENESS_SIZE, 3)
    base = keras.applications.MobileNetV2(input_shape=size, include_top=False, weights=weights)
    base.trainable = False

    inputs = keras.Input(size)
    x = layers.RandomFlip("horizontal")(inputs)
    x = layers.RandomRotation(0.05)(x)
    x = layers.RandomZoom(0.1)(x)
    x = layers.RandomBrightness(0.2)(x)
    x = layers.RandomContrast(0.2)(x)
    x = layers.Rescaling(1 / 127.5, offset=-1)(x)
    x = base(x, training=False)       # keeps batch normalisation frozen
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    outputs = layers.Dense(1, activation="sigmoid")(x)
    return keras.Model(inputs, outputs), base


def error_rates(scores, targets, threshold):
    scores, targets = np.asarray(scores), np.asarray(targets)
    accepted = scores >= threshold
    return {
        "accuracy": float(np.mean(accepted == (targets == 1))),
        "spoofs_accepted": float(np.mean(accepted[targets == 0])),
        "real_rejected": float(np.mean(~accepted[targets == 1])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--fine-epochs", type=int, default=5)
    parser.add_argument("--weights", default="imagenet", help="'imagenet' or 'none'")
    args = parser.parse_args()

    groups = find_sessions(config.LIVENESS_DATA)
    for name, sessions in groups.items():
        count = sum(len(s) for s in sessions)
        print(f"{name}: {count} images in {len(sessions)} sessions")
        if len(sessions) < MIN_SESSIONS or count < MIN_IMAGES:
            raise SystemExit(
                f"Not enough '{name}' data. Record at least {MIN_SESSIONS} sessions "
                f"and {MIN_IMAGES} images on the Liveness page.")

    import tf_keras as keras

    keras.utils.set_random_seed(SEED)
    train, test = split_sessions(groups)
    x_train, y_train = load(train)
    x_test, y_test = load(test)
    print(f"Training on {len(train)} images, testing on {len(test)} held-back images")

    # Balance the two classes if one has many more images.
    reals = y_train.sum()
    weights = {0: len(y_train) / (2 * (len(y_train) - reals)), 1: len(y_train) / (2 * reals)}

    model, base = build_model(None if args.weights == "none" else args.weights)

    def fit(epochs, rate):
        model.compile(keras.optimizers.Adam(rate), "binary_crossentropy", metrics=["accuracy"])
        model.fit(x_train, y_train, epochs=epochs, batch_size=16, class_weight=weights, verbose=2)

    fit(args.epochs, 1e-3)
    if args.fine_epochs:
        base.trainable = True
        for layer in base.layers[:-30]:
            layer.trainable = False
        fit(args.fine_epochs, 1e-5)

    scores = model.predict(x_test, verbose=0)[:, 0]
    report = error_rates(scores, y_test, config.LIVENESS_THRESHOLD)
    report.update(train_images=len(train), test_images=len(test))

    config.MODEL_DIR.mkdir(exist_ok=True)
    model.save(config.LIVENESS_MODEL)
    config.LIVENESS_REPORT.write_text(json.dumps(report, indent=2))

    print("\nResults on sessions the model never saw:")
    print(f"  accuracy        {report['accuracy']:.1%}")
    print(f"  spoofs accepted {report['spoofs_accepted']:.1%}")
    print(f"  real rejected   {report['real_rejected']:.1%}")
    print(f"Saved {config.LIVENESS_MODEL}. Restart app.py to use it.")


if __name__ == "__main__":
    main()
