# ⚡ Electric Billing System

A modern Flask application for generating professional, digitally signed electricity bills for landlords/tenants. Features automatic invoice numbering, SQLite storage, cryptographic signatures, and a modern responsive UI.

## ✨ Features

- **Modern UI**: Clean, responsive interface with separate cards for bill generation and verification
- **Digital Signatures**: RSA PKCS#1 v1.5 SHA-256 signatures embedded in PDF metadata
- **Invoice Storage**: SQLite database stores all invoice details and signatures
- **PDF Generation**: Professional INR-formatted bills with signature pages
- **Verification System**: Verify any invoice by number with or without PDF upload
- **No Customer ID Required**: Simplified form with just name and address

## 🚀 Quick Start

1. **Setup Environment**:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. **Generate RSA Keys**:
```bash
python keygen.py
```

3. **Run the Application**:
```bash
FLASK_APP=app.py flask run
# Or specify a different port if 5000 is in use:
FLASK_APP=app.py FLASK_RUN_PORT=5001 flask run
```

4. **Use the Application**:
   - Open http://127.0.0.1:5000/ (or 5001 if using alternate port)
   - Fill the "Generate Bill" form with consumer details and meter readings
   - Download the signed PDF with automatic invoice number
   - Use "Verify Bill" section to validate any invoice signature

## 📋 What You Get

- **Signed PDF**: Professional bill with embedded digital signature
- **Invoice Storage**: All bills stored in SQLite database (`invoices.db`)
- **Verification**: Cryptographic verification of signatures
- **Modern Interface**: Responsive design that works on desktop and mobile

## 🔧 API Endpoints

- `GET /` - Main interface with bill generation and verification forms
- `POST /generate` - Generate and download signed PDF bill
- `POST /verify_invoice` - Verify invoice signature by number (with optional PDF)
- `POST /verify` - Legacy endpoint for direct signature verification

## 🛡️ Security Notes

**For Production Use:**
- Move private keys to secure storage (HSM/KMS)
- Enable HTTPS
- Add authentication/authorization
- Implement rate limiting
- Add comprehensive input validation
- Set up audit logging

This is a development prototype - secure appropriately for production deployment.
