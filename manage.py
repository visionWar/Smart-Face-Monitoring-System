"""Owner's commands.

python manage.py create-admin   make an admin account on this computer
python manage.py new-keys       print two new secret keys for the online version
python manage.py upload         send the model files to your online database
"""
import re
import secrets
import subprocess
import sys
from getpass import getpass
from urllib.parse import quote_plus


def create_admin():
    import config
    from auth import create_user
    from database import Database

    email = input("Admin e-mail: ")
    password = getpass("Password (hidden, 10+ characters): ")
    if password != getpass("Repeat password: "):
        raise SystemExit("The passwords do not match.")
    try:
        create_user(Database(config.DB_PATH), email, password, "admin")
    except ValueError as error:
        raise SystemExit(str(error))
    print("Admin account created.")


def new_keys():
    from cryptography.fernet import Fernet

    print("Copy these into Render. Keep them private, and keep a copy of DATA_KEY:")
    print("without it the saved face data cannot be read.\n")
    print("SECRET_KEY =", secrets.token_urlsafe(48))
    print("DATA_KEY   =", Fernet.generate_key().decode())


def cluster_address(text):
    """The cluster's host name, found in whatever was pasted."""
    found = re.search(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.mongodb\.net", text)
    return found.group(0) if found else None


def connection_string(host, user, password):
    # Encoding lets the password contain any character.
    return (f"mongodb+srv://{quote_plus(user)}:{quote_plus(password)}@{host}"
            "/?retryWrites=true&w=majority&appName=Cluster0")


def upload():
    from pymongo.errors import OperationFailure, PyMongoError

    from cloud import upload_models
    from mongo_database import connect

    print("Paste the string from Atlas (Connect > Drivers). It can still say <db_password>.")
    host = cluster_address(getpass("String (hidden): "))
    if not host:
        raise SystemExit("No '....mongodb.net' address in that. Copy it again from Atlas.")
    print(f"Cluster: {host}")
    user = input("Database username [facemonitor]: ").strip() or "facemonitor"
    password = getpass("That user's password (hidden): ").strip()
    uri = connection_string(host, user, password)
    try:
        db = connect(uri)
        db.command("ping")
        print("Connected. Uploading, this takes a few minutes...")
        upload_models(db)
    except OperationFailure:
        raise SystemExit("MongoDB refused: wrong username or password, or the user "
                         "lacks readWrite on face_monitor.")
    except PyMongoError as error:
        raise SystemExit(f"Could not reach the database ({type(error).__name__}). "
                         "Check your IP address in Atlas Network Access.")
    print("Done.")
    if sys.platform == "win32" and input("Copy MONGODB_URI for Render? [y/N] ").lower() == "y":
        subprocess.run("clip", input=uri, text=True, check=True)
        print("Copied. Paste it into Render's MONGODB_URI box.")


if __name__ == "__main__":
    commands = {"create-admin": create_admin, "new-keys": new_keys, "upload": upload}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
