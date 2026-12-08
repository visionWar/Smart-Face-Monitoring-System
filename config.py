"""Settings for Smart Face Monitor. Change the numbers here to tune behaviour."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("FACE_MONITOR_DATA") or BASE_DIR / "data")
MODEL_DIR = BASE_DIR / "models"
DB_PATH = DATA_DIR / "faces.db"

# DeepFace stores its weights under DEEPFACE_HOME. Keep them inside the project.
os.environ.setdefault("DEEPFACE_HOME", str(MODEL_DIR))
os.environ.setdefault("TF_USE_LEGACY_KERAS", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

# Online version: set by environment variables, never written in the code.
MONGODB_URI = os.environ.get("MONGODB_URI")
CLOUD = bool(MONGODB_URI)
# The small models need no TensorFlow. Used online; training stays on your computer.
SLIM = CLOUD or os.environ.get("FACE_MONITOR_SLIM") == "1"
SLIM_DIR = MODEL_DIR / "slim"

YUNET_PATH = MODEL_DIR / "face_detection_yunet_2023mar.onnx"
YUNET_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
    "models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
EMBEDDING_MODEL = "Facenet512"

# A face matches a person when cosine similarity is at least this.
# Higher = fewer false accepts, more false rejects.
MATCH_THRESHOLD = 0.70

DETECTION_CONFIDENCE = 0.85
MIN_FACE_PIXELS = 80
MIN_SHARPNESS = 40.0          # variance of Laplacian; lower means blurry

LIVENESS_DATA = DATA_DIR / "liveness"
LIVENESS_MODEL = MODEL_DIR / "liveness.keras"
LIVENESS_REPORT = MODEL_DIR / "liveness_report.json"
LIVENESS_LABELS = ("real", "screen", "print")
LIVENESS_SIZE = 160
LIVENESS_CROP_SCALE = 2.0     # crop width compared with the face box
LIVENESS_THRESHOLD = 0.5      # higher = stricter against photos

# Public "Try demo" on the sign-in page. Set DEMO_MODE=0 to switch it off.
DEMO_ENABLED = os.environ.get("DEMO_MODE", "1") != "0"
DEMO_SECONDS = 600            # a visitor's face data is dropped after this
DEMO_MAX_VISITORS = 20
DEMO_MAX_FRAMES = 400
DEMO_FRAME_GAP = 0.5          # seconds between frames
DEMO_MAX_UPLOAD = 600_000     # characters of one picture
DEMO_PHOTOS = 5               # taken from a visitor,
DEMO_PHOTOS_NEEDED = 2        # of which this many must be good

ENROL_MIN_PHOTOS = 3
ENROL_MAX_PHOTOS = 8

# Attendance is marked only after this many matching frames inside the window,
# so one lucky frame cannot mark someone present.
CONFIRM_FRAMES = 3
CONFIRM_WINDOW_SECONDS = 8

ALERT_COOLDOWN_SECONDS = 60   # one alert per stranger in this time
ALERT_SAME_STRANGER = 0.6     # similarity that counts as the same unknown face
ALERT_KEEP = 200              # older snapshots are deleted
