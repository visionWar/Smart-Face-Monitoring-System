# Smart Face Monitor

Face recognition attendance using Python, Flask, OpenCV and TensorFlow.

- Mark attendance by looking at a camera, in sessions you start and finish
- Reject photos and phone screens with a CNN you train yourself
- Alert on unknown faces
- Admin and staff sign-in, and a public **Try demo** that saves nothing

## How it works

webcam → YuNet finds faces → FaceNet512 turns each face into 512 numbers →
closest enrolled face (or "Unknown") → photo/screen check → attendance or alert

New people need only a few photos. Nothing is retrained.

## Run it on your computer (Windows, Python 3.12)

```powershell
git clone https://github.com/visionWar/Smart-Face-Monitoring-System.git
cd Smart-Face-Monitoring-System
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_models.py
.\.venv\Scripts\python.exe manage.py create-admin
.\.venv\Scripts\python.exe app.py
```

Then open http://127.0.0.1:5000 and sign in.

## How to become admin

There is **no sign-up page**, so nobody can make themselves admin from the website.

**On your own computer**

1. In the project folder, run:

   ```powershell
   .\.venv\Scripts\python.exe manage.py create-admin
   ```

2. Type an e-mail, then a password of 10 or more characters, twice. The password
   stays invisible while you type. You should see `Admin account created.`
3. Run `app.py` and sign in. An admin sees **Enrol**, **Liveness data** and
   **Accounts** in the sidebar.

This account exists only on that computer.

**On the online site**

The owner of the deployment sets `ADMIN_EMAIL` and `ADMIN_PASSWORD` in Render.
The first admin is created from them when the site starts with no accounts.

**Adding more people**

An admin opens **Accounts** and adds an e-mail, a password and a role.

| Role | Can do |
|---|---|
| Admin | Everything, including enrolling, deleting and managing accounts |
| Staff | Take attendance and view people, records and alerts |

Create a second admin as a backup: there is no "forgot password" yet.

## Why you need the whole project to run it

`app.py` only starts the website. It does its work through the other files, so
copying one file, or leaving a folder out, stops the app.

| Part | What breaks without it |
|---|---|
| `app.py` | Nothing starts |
| `engine.py`, `photos.py`, `slim.py` | No face finding or recognition |
| `liveness.py`, `train_liveness.py` | No photo and screen check |
| `database.py`, `mongo_database.py` | Nothing can be saved |
| `auth.py`, `manage.py` | No sign-in or admin account |
| `alerts.py`, `demo.py` | No alerts or demo |
| `config.py` | No settings, so no other file can load |
| `templates/`, `static/` | No pages, design or camera controls |
| `requirements.txt` | You cannot install the libraries it depends on |

Two things are **not** in this repository and are created on your computer:

- `models/`: the face models, downloaded by `setup_models.py` (too large for the code)
- `data/`: your accounts, face data and records (private, never uploaded)

**People who use the online site need none of this.** They only need a browser,
a camera and, for the portal, an account. The code runs on the server.

## Using it

- **Enrol** a person with a few webcam photos, after they agree.
- **Start attendance** opens a session and the camera. **Finish attendance** saves
  it under Records and clears the live list.
- **Alerts** holds a snapshot when an unknown face, or a photo or screen of an
  enrolled person, is seen for several frames (at most one a minute each).

## Try demo

The sign-in page has a **Try demo** button. A visitor registers their own face and
tests recognition and the photo check. Their face data is held in memory only,
never written to the database, and dropped when they leave or after 10 minutes.
Set `DEMO_MODE=0` to remove it, for example for a real organisation.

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

## Put it online (Render free plan + MongoDB Atlas)

The server runs small converted models without TensorFlow (under 400 MB of
memory). Face data and snapshots are encrypted in the database.

1. In MongoDB Atlas, copy the connection string of a database user. Under Network
   Access, Render needs to be allowed (the free plan has no fixed address, so this
   usually means `0.0.0.0/0`; use a long random database password).
2. On your computer, make the model files and send them to the database:

   ```powershell
   .\.venv\Scripts\python.exe export_models.py
   .\.venv\Scripts\python.exe manage.py upload
   ```

3. Make the two keys: `.\.venv\Scripts\python.exe manage.py new-keys`
4. In Render choose **New > Blueprint**, pick this repository and fill in
   `MONGODB_URI`, `SECRET_KEY`, `DATA_KEY`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
5. Open the site, sign in, then delete `ADMIN_PASSWORD` in Render.

People must be enrolled again on the online site. After retraining the liveness
model, repeat step 2 and restart the Render service. The free plan sleeps when
idle, so the first visit is slow.

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

## Tuning

`config.py` holds the match threshold and photo quality limits.

## Privacy

Enrolment photos are not saved, only face embeddings. Enrolment needs consent, and
deleting a person removes their face data and history.

Alerts **do** save a face snapshot of the person seen, until you delete it (only
the latest 200 are kept). Tell people the camera does this.

The Liveness data page **does** save face images, in `data/liveness`. Record only
people who agree. They are removed with that page's delete button, not by deleting
a person. Do not commit or share the `data` folder.

## Current limits

- The liveness check is off until you train it, and no such check is foolproof.
- One organisation only.
- The local database is not encrypted (the online one encrypts face data).
- Accuracy has not been measured on a real test set.
