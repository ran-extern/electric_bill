#!/usr/bin/env python3
"""Utility script to update admin credentials for the Electric Billing System."""

import json
import getpass
from pathlib import Path
from werkzeug.security import generate_password_hash

CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "admin_credentials.json"
)


def main():
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)

    username = input("New admin username: ").strip()
    if not username:
        print("Username cannot be empty.")
        return

    password = getpass.getpass("New admin password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match. Aborting.")
        return
    if not password:
        print("Password cannot be empty.")
        return

    payload = {
        "admin_username": username,
        "admin_password_hash": generate_password_hash(password),
    }
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)

    print(f"Updated credentials stored at {CONFIG_PATH}.")
    print(
        "Changes take effect immediately; open admin login to use the new credentials."
    )


if __name__ == "__main__":
    main()
