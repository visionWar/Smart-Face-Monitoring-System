"""Download the two model files once. Run: python setup_models.py"""
import urllib.request

import config


def main():
    config.MODEL_DIR.mkdir(exist_ok=True)

    if not config.YUNET_PATH.exists():
        print("Downloading YuNet face detector...")
        partial = config.YUNET_PATH.with_suffix(".part")
        urllib.request.urlretrieve(config.YUNET_URL, partial)
        partial.replace(config.YUNET_PATH)

    print(f"Loading {config.EMBEDDING_MODEL} (downloads weights on first run)...")
    from deepface import DeepFace

    DeepFace.build_model(config.EMBEDDING_MODEL)
    print("Models are ready.")


if __name__ == "__main__":
    main()
