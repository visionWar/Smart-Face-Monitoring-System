"""Owner's commands.

python manage.py create-admin   make an admin account on this computer
python manage.py new-keys       print two new secret keys for the online version
python manage.py upload         send the model files to your online database
"""
import secrets
import sys
from getpass import getpass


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


def upload():
    from cloud import upload_models
    from mongo_database import connect

    uri = getpass("Paste your MongoDB connection string (hidden): ").strip()
    upload_models(connect(uri))
    print("Done.")


if __name__ == "__main__":
    commands = {"create-admin": create_admin, "new-keys": new_keys, "upload": upload}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
