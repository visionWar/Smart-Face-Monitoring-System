# Smart Face Monitor

Face recognition attendance using Python, Flask, OpenCV and TensorFlow.

## How it works

webcam → YuNet finds faces → FaceNet512 turns each face into 512 numbers →
closest enrolled face (or "Unknown") → photo/screen check → attendance or alert

New people need only a few photos. Nothing is retrained.

## Accounts

Everyone signs in. **Admins** can enrol and delete people, manage accounts and
collect liveness images. **Staff** take attendance and view records and alerts.

On your own computer, make the first admin once:

```powershell
.\.venv\Scripts\python.exe manage.py create-admin
```

## Put it online (Render free plan + MongoDB Atlas)

The server runs small converted models without TensorFlow (about 300 MB of
memory). Face data and snapshots are encrypted in the database.

1. In MongoDB Atlas, copy the connection string of a database user. Under Network
   Access, Render needs to be allowed (the free plan has no fixed address, so this
   usually means `0.0.0.0/0`; use a long random database password).
2. On your computer, make the model files and send them to the database:

   ```powershell
   .\.venv\Scripts\python.exe export_models.py
   ```

   ```powershell
   .\.venv\Scripts\python.exe manage.py upload
   ```

3. Make the two keys: `python manage.py new-keys`.
4. In Render choose **New > Blueprint**, pick this repository and fill in
   `MONGODB_URI`, `SECRET_KEY`, `DATA_KEY`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
5. Open the site, sign in, then delete `ADMIN_PASSWORD` in Render.

People must be enrolled again on the online site. After retraining the liveness
model, repeat step 2 and restart the Render service. The free plan sleeps when
idle, so the first visit is slow.

## Using it

- **Start attendance** opens a session and the camera. **Finish attendance** saves
  it under Records and clears the live list.
- **Alerts** holds a snapshot when an unknown face, or a photo or screen of an
  enrolled person, is seen for several frames (at most one a minute each).

## Setup (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_models.py
```

## Run

```powershell
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000, enrol a person, then start the camera on the Live page.

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

## Liveness check (photo and screen rejection)

1. On the **Liveness data** page, record several sessions of real faces, of faces
   shown on a phone screen, and of printed photos. Vary the person, light and
   distance between sessions. Aim for 200 or more real and 200 or more fake images.
2. Train (the first run downloads MobileNetV2 ImageNet weights, about 9 MB, from
   Google's TensorFlow storage):

   ```powershell
   .\.venv\Scripts\python.exe train_liveness.py
   ```

3. Restart `app.py`. The Live page shows that the check is on.

The reported accuracy covers only your camera, rooms and people. Delete
`models/liveness.keras` to switch the check off.

## Tuning

`config.py` holds the match threshold and photo quality limits.

## Privacy

Enrolment photos are not saved, only face embeddings, in `data/faces.db`.
Enrolment needs consent, and deleting a person removes their face data and history.

Alerts **do** save a face snapshot of the person seen, in the database, until you
delete it (only the latest 200 are kept). Tell people the camera does this.

The Liveness data page **does** save face images, in `data/liveness`. Record only
people who agree. They are removed with that page's delete button, not by deleting
a person. Do not commit or share the `data` folder.

## Current limits

- The liveness check is off until you train it, and no such check is foolproof.
- One organisation only.
- The local database is not encrypted (the online one encrypts face data).
- Accuracy has not been measured on a real test set.

## Next steps

1. Measure false accepts and false rejects for recognition
