# ⚡ Electric Billing System

A modern Flask application for generating professional, digitally signed electricity bills for landlords and tenants. Generation is now gated behind an admin login, while verification and downloads remain publicly accessible.

## ✨ Feature Highlights

- **Admin Console** – `/admin` exposes bill generation only to signed-in administrators, complete with inactivity timeout and logout.
- **Public Verification Portal** – the home page allows anyone to verify invoices (PDF upload required) and browse/download saved bills.
- **Cryptographic Signatures** – PDFs are signed with RSA PKCS#1 v1.5 (SHA-256) and show the signature block on the first page.
- **SQLite Persistence** – invoices, signatures, and optional meter images are stored in `invoices.db` for future verification.
- **Dynamic Credential Reload** – updating `config/admin_credentials.json` (via script or manually) takes effect immediately without restarting the server.

## 🗂️ Key Project Folders

| Path                      | Purpose |
|---------------------------|---------|
| `keys/`                   | Holds `private.pem` and `public.pem` used for signing and verification. |
| `config/`                 | Stores `admin_credentials.json` with the hashed admin username/password. |
| `scripts/`                | Utility helpers such as `set_admin_credentials.py` for credential rotation. |
| `templates/`              | Jinja templates for public, admin, and login pages. |
| `invoices.db`             | SQLite database containing generated invoice records. |

## ✅ Prerequisites

- Python 3.11+ (tested) with `pip`
- OpenSSL (only if you prefer manual key generation)
- (Optional) A virtual environment tool such as `python3 -m venv`

## 🚀 Setup Guide

### 1. Create & Activate a Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Provision Signing Keys (`keys/`)

Generate the required RSA key pair. The bundled helper script will create the `keys` directory and drop both PEM files in place:

```bash
python keygen.py
```

You should now have:

- `keys/private.pem` – **Keep this secret**; it signs every bill.
- `keys/public.pem` – Safe to share; used for verification.

> **Tip:** Both files are already listed in `.gitignore`. Never commit the private key.

### 4. Configure Admin Credentials (`config/`)

On first run the app writes a default credential file with username `admin` and password `admin123` (hashed before storage). Update it immediately:

```bash
python scripts/set_admin_credentials.py
```

The script prompts for a username/password, hashes the password, and saves the payload to `config/admin_credentials.json`. The Flask app watches this file’s modification time—changes take effect on the very next request. No restart is needed.

### 5. Launch the Development Server

```bash
python app.py
```

Environment variables you may want to set:

- `FLASK_SECRET_KEY` – Overrides the default secret used for session cookies.
- `FLASK_ENV=production` – Switches off the auto reloader in production (when using a WSGI server).

Visit `http://127.0.0.1:5000/` for the public portal or `http://127.0.0.1:5000/admin/login` to sign in as an administrator.

## 💡 Using the Application

### Public Portal (`/`)

- Verify invoices by entering the invoice number and uploading the PDF you received.
- Browse saved invoices and download the official signed copy (`/invoices`).

### Admin Console (`/admin`)

- Sign in at `/admin/login` with the credentials from `config/admin_credentials.json`.
- Successful login drops you on the admin dashboard where you can generate new invoices.
- Sessions expire after 30 minutes of inactivity; you’ll be prompted to log in again.
- The **Logout** link immediately clears the session.

### Credential Rotation

- Run `python scripts/set_admin_credentials.py` any time you need new credentials.
- The JSON file is hashed, so plaintext passwords never touch disk.
- Because the app reloads credentials dynamically, users will be forced to log in with the new values on their next request.

## 🗃️ Data & Persistence

- Invoices live in the project root as `invoices.db` (SQLite). Moving or backing up this file preserves all history.
- The database schema is auto-created on first access; no migrations are required.

## 🚢 Deployment Notes

1. **Harden secrets** – set a strong `FLASK_SECRET_KEY`, rotate admin credentials, and secure `keys/private.pem` (consider environment-specific storage or HSM/KMS).
2. **Use a production WSGI server** – e.g. Gunicorn or uWSGI behind Nginx:
   ```bash
   gunicorn --bind 0.0.0.0:8000 --workers 3 app:app
   ```
3. **Enable HTTPS** and configure a reverse proxy for TLS termination, static file caching, and request limits.
4. **Back up** `invoices.db`, `config/admin_credentials.json`, and the `keys/` directory regularly.
5. **Monitor logs** and consider adding audit logging if compliance is required.

## 🧪 Testing

Install dev dependencies (already listed) and run tests with `pytest`.

```bash
pytest
```

## 📎 Handy Scripts & Utilities

| Script | Description |
|--------|-------------|
| `keygen.py` | Generates the RSA key pair used by the application. |
| `scripts/set_admin_credentials.py` | Prompts for a username/password, hashes it, and updates `config/admin_credentials.json`. |

## 🛡️ Security Checklist

- Keep `keys/private.pem` out of source control and restrict filesystem permissions.
- Rotate admin credentials regularly via the helper script.
- Always run behind HTTPS in production.
- Configure proper logging, monitoring, and backups.

Feel free to extend the project with audit logs, multifactor authentication, or containerization depending on your deployment needs.
