"""Model files kept in MongoDB, so they never need to be in the public code."""
import gridfs

import config

MODEL_FILES = (config.YUNET_PATH.name, "facenet.tflite", "liveness.tflite")


def upload_models(db):
    fs = gridfs.GridFS(db, "models")
    for name in MODEL_FILES:
        path = config.SLIM_DIR / name
        for old in fs.find({"filename": name}):
            fs.delete(old._id)
        if path.exists():
            fs.put(path.read_bytes(), filename=name)
            print(f"uploaded {name}")


def download_models(db):
    fs = gridfs.GridFS(db, "models")
    config.SLIM_DIR.mkdir(parents=True, exist_ok=True)
    for name in MODEL_FILES:
        path = config.SLIM_DIR / name
        stored = fs.find_one({"filename": name})
        if stored:
            partial = path.with_suffix(".part")
            partial.write_bytes(stored.read())
            partial.replace(path)
        elif name != "liveness.tflite":
            raise RuntimeError(f"{name} is not in the database. Run: python manage.py upload")
