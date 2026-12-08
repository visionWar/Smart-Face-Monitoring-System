"""Make the small model files for the online version. Run on your own computer.

Run again after retraining the liveness model: python export_models.py
"""
import shutil

import config


def convert(model, path):
    import tensorflow as tf

    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.target_spec.supported_types = [tf.float16]
    path.write_bytes(converter.convert())
    print(f"{path.name}: {path.stat().st_size / 1e6:.1f} MB")


def main():
    from deepface import DeepFace

    config.SLIM_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(config.YUNET_PATH, config.SLIM_DIR / config.YUNET_PATH.name)
    convert(DeepFace.build_model(config.EMBEDDING_MODEL).model, config.SLIM_DIR / "facenet.tflite")

    target = config.SLIM_DIR / "liveness.tflite"
    if config.LIVENESS_MODEL.exists():
        import tf_keras

        convert(tf_keras.models.load_model(config.LIVENESS_MODEL, compile=False), target)
    else:
        target.unlink(missing_ok=True)
        print("No liveness model yet, so the online photo check will be off.")


if __name__ == "__main__":
    main()
