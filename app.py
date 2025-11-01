from flask import (
    Flask,
    render_template,
    request,
    send_file,
    jsonify,
    abort,
    redirect,
    url_for,
    session,
)
from io import BytesIO
from pdf_generator import create_receipt_pdf
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15
from Crypto.Hash import SHA256
from pypdf import PdfReader, PdfWriter
import json
import re
from pathlib import Path
from werkzeug.security import check_password_hash, generate_password_hash
import time
import os
from urllib.parse import urlparse
import db
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-me-please")

PRIVATE_KEY_PATH = "keys/private.pem"
PUBLIC_KEY_PATH = "keys/public.pem"
ADMIN_CREDENTIALS_PATH = Path("config/admin_credentials.json")
_CREDS_CACHE = {"username": None, "password_hash": None, "mtime": None}
ADMIN_SESSION_TIMEOUT_SECONDS = 30 * 60  # 30 minutes


def _write_default_credentials() -> dict:
    default_username = "admin"
    default_password = "admin123"
    password_hash = generate_password_hash(default_password)
    payload = {
        "admin_username": default_username,
        "admin_password_hash": password_hash,
    }
    with open(ADMIN_CREDENTIALS_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return {"username": default_username, "password_hash": password_hash}


def _load_credentials_from_disk() -> dict:
    try:
        with open(ADMIN_CREDENTIALS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        username = data.get("admin_username")
        password_hash = data.get("admin_password_hash")
        if username and password_hash:
            return {"username": username, "password_hash": password_hash}
    except (OSError, json.JSONDecodeError):
        pass
    return _write_default_credentials()


def get_admin_credentials() -> dict:
    ADMIN_CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not ADMIN_CREDENTIALS_PATH.exists():
        creds = _write_default_credentials()
        _CREDS_CACHE.update(creds)
        _CREDS_CACHE["mtime"] = ADMIN_CREDENTIALS_PATH.stat().st_mtime
        return creds

    mtime = ADMIN_CREDENTIALS_PATH.stat().st_mtime
    if _CREDS_CACHE["mtime"] != mtime:
        creds = _load_credentials_from_disk()
        _CREDS_CACHE.update(creds)
        _CREDS_CACHE["mtime"] = mtime

    if not _CREDS_CACHE["username"] or not _CREDS_CACHE["password_hash"]:
        creds = _load_credentials_from_disk()
        _CREDS_CACHE.update(creds)
        _CREDS_CACHE["mtime"] = ADMIN_CREDENTIALS_PATH.stat().st_mtime

    return {
        "username": _CREDS_CACHE["username"],
        "password_hash": _CREDS_CACHE["password_hash"],
    }


def _check_admin_session():
    creds = get_admin_credentials()
    if not session.get("admin_logged_in"):
        return False, None

    if session.get("admin_username") != creds["username"]:
        session.clear()
        return False, "creds_changed"

    last_seen = session.get("admin_last_seen", 0)
    now = time.time()
    if now - last_seen > ADMIN_SESSION_TIMEOUT_SECONDS:
        session.clear()
        return False, "timeout"

    session["admin_last_seen"] = now
    return True, None


def _ensure_admin():
    ok, reason = _check_admin_session()
    if ok:
        return None

    params = {}
    if reason:
        params["reason"] = reason
    params["next"] = (
        request.url if request.method == "GET" else url_for("admin_dashboard")
    )
    return redirect(url_for("admin_login", **params))


def _is_safe_redirect(target: str) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.netloc == "" and target.startswith("/")


get_admin_credentials()


def sign_bytes(data: bytes) -> bytes:
    key = RSA.import_key(open(PRIVATE_KEY_PATH, "rb").read())
    h = SHA256.new(data)
    signature = pkcs1_15.new(key).sign(h)
    return signature


def verify_bytes(data: bytes, signature: bytes) -> bool:
    key = RSA.import_key(open(PUBLIC_KEY_PATH, "rb").read())
    h = SHA256.new(data)
    try:
        pkcs1_15.new(key).verify(h, signature)
        return True
    except (ValueError, TypeError):
        return False


@app.route("/")
def index():
    return render_template("form.html")


@app.route("/admin")
def admin_dashboard():
    redirect_response = _ensure_admin()
    if redirect_response:
        return redirect_response

    return render_template("admin.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    message = None
    reason = request.args.get("reason")
    if reason == "timeout":
        message = "Session timed out. Please sign in again."
    elif reason == "creds_changed":
        message = "Credentials were updated. Please sign in with the new username and password."
    elif request.args.get("logged_out") == "1":
        message = "You have been logged out."

    if message is None:
        message = "Sign in to access the administrator console."

    error = None
    next_target = request.values.get("next")
    if not _is_safe_redirect(next_target):
        next_target = url_for("admin_dashboard")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        creds = get_admin_credentials()

        if username == creds["username"] and check_password_hash(
            creds["password_hash"], password
        ):
            session.clear()
            session["admin_logged_in"] = True
            session["admin_username"] = creds["username"]
            session["admin_last_seen"] = time.time()
            session.permanent = False
            return redirect(next_target)
        else:
            error = "Invalid username or password."

    return render_template(
        "admin_login.html",
        message=message,
        error=error,
        next_target=next_target,
    )


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login", logged_out="1"))


@app.route("/invoices")
def list_invoices():
    db.init_db()
    invoices = db.list_invoices()
    # Format amounts and dates for display convenience
    for inv in invoices:
        amount = inv.get("amount")
        if amount is not None:
            inv["amount"] = float(amount)
    return render_template("invoices.html", invoices=invoices)


@app.route("/generate", methods=["POST"])
def generate():
    redirect_response = _ensure_admin()
    if redirect_response:
        return redirect_response
    prev = float(request.form.get("previous"))
    curr = float(request.form.get("current"))
    rate = float(request.form.get("rate", 10))
    consumer_name = request.form.get("consumer_name", "Unknown")
    consumer_address = request.form.get("consumer_address", "")
    from_date = request.form.get("from_date", "")
    to_date = request.form.get("to_date", "")

    # Handle image uploads
    previous_meter_image = None
    current_meter_image = None

    if "previous_meter_image" in request.files:
        file = request.files["previous_meter_image"]
        if file.filename != "":
            previous_meter_image = file.read()

    if "current_meter_image" in request.files:
        file = request.files["current_meter_image"]
        if file.filename != "":
            current_meter_image = file.read()

    def _parse_rotation(field_name: str) -> int:
        try:
            value = int(request.form.get(field_name, 0))
        except (TypeError, ValueError):
            return 0
        return value % 360

    previous_meter_rotation = _parse_rotation("previous_meter_rotation")
    current_meter_rotation = _parse_rotation("current_meter_rotation")

    if curr < prev:
        return "Current reading must be >= previous reading", 400
    usage = curr - prev
    amount = round(usage * rate, 2)

    # generate invoice number
    invoice_no = datetime.utcnow().strftime("INV%Y%m%d%H%M%S")

    # ensure DB exists
    db.init_db()

    # Create PDF (unsigned)
    unsigned_pdf = create_receipt_pdf(
        prev,
        curr,
        usage,
        rate,
        amount,
        consumer_name,
        consumer_address,
        from_date,
        to_date,
        previous_meter_image,
        current_meter_image,
        previous_meter_rotation=previous_meter_rotation,
        current_meter_rotation=current_meter_rotation,
    )

    # Sign PDF bytes (detached signature)
    signature = sign_bytes(unsigned_pdf)
    signature_hex = signature.hex()

    # Recreate PDF with signature page by calling create_receipt_pdf with signature
    signed_pdf = create_receipt_pdf(
        prev,
        curr,
        usage,
        rate,
        amount,
        consumer_name,
        consumer_address,
        from_date,
        to_date,
        previous_meter_image,
        current_meter_image,
        previous_meter_rotation=previous_meter_rotation,
        current_meter_rotation=current_meter_rotation,
        invoice_no=invoice_no,
        signature_hex=signature_hex,
    )

    # Embed signature hex into PDF metadata (/Info)
    reader = PdfReader(BytesIO(signed_pdf))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    # preserve existing info and add signature
    info = reader.metadata or {}
    # add a custom key
    info_dict = {**info}
    info_dict["/SignatureHex"] = signature_hex
    writer.add_metadata(info_dict)

    out_buf = BytesIO()
    writer.write(out_buf)
    out_buf.seek(0)

    # store invoice record including PDF blobs
    out_buf.seek(0)
    signed_pdf_bytes = out_buf.read()
    record = {
        "invoice_no": invoice_no,
        "consumer_name": consumer_name,
        "consumer_address": consumer_address,
        "from_date": from_date,
        "to_date": to_date,
        "previous": prev,
        "current": curr,
        "usage": usage,
        "rate": rate,
        "amount": amount,
        "previous_meter_image": previous_meter_image,
        "current_meter_image": current_meter_image,
        "signature_hex": signature_hex,
        "unsigned_pdf": unsigned_pdf,
        "signed_pdf": signed_pdf_bytes,
        "created_at": datetime.utcnow().isoformat(),
    }
    db.store_invoice(record)

    # Reset buffer position for download
    out_buf.seek(0)
    return send_file(
        out_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{invoice_no}.pdf",
    )


@app.route("/verify_invoice", methods=["POST"])
def verify_invoice():
    file = request.files.get("file")
    if not file or file.filename == "":
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>The original PDF must be uploaded for verification.</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            400,
        )

    uploaded_pdf = file.read()
    if not uploaded_pdf:
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>The uploaded file appears to be empty.</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            400,
        )

    try:
        reader = PdfReader(BytesIO(uploaded_pdf))
        extracted_text = ""
        for page in reader.pages[:2]:
            page_text = page.extract_text() if page else ""
            if page_text:
                extracted_text += page_text + "\n"
    except Exception:
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>Unable to read the PDF. Please upload the original invoice PDF.</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            400,
        )

    invoice_match = re.search(r"Invoice No:\s*([A-Za-z0-9\-]+)", extracted_text)
    if not invoice_match:
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>The invoice number could not be read from the PDF.</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            400,
        )

    invoice_no = invoice_match.group(1).strip()

    amount_match = re.search(
        r"Total \(INR\):\s*([0-9]+(?:\.[0-9]{1,2})?)", extracted_text
    )
    pdf_amount_value = float(amount_match.group(1)) if amount_match else None

    db.init_db()
    record = db.get_invoice(invoice_no)
    if not record:
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Invoice Not Found</h2>
        <p>Invoice number <strong>{invoice_no}</strong> was not found in our records</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            404,
        )

    stored_sig = record.get("signature_hex")

    # Signature verification using stored unsigned PDF
    signature_ok = False
    signature_message = "Signature verification failed"
    if stored_sig and record.get("unsigned_pdf"):
        try:
            signature_ok = verify_bytes(
                record["unsigned_pdf"], bytes.fromhex(stored_sig)
            )
            signature_message = (
                "Signature verification passed"
                if signature_ok
                else "Signature verification failed"
            )
        except Exception:
            signature_ok = False
            signature_message = "Signature verification failed (exception raised)"
    else:
        signature_message = "Signature data unavailable for this invoice"

    # Integrity check: uploaded PDF must match stored signed PDF exactly
    integrity_ok = False
    integrity_message = "Uploaded PDF does not match stored copy"
    stored_signed_pdf = record.get("signed_pdf")
    if stored_signed_pdf:
        integrity_ok = uploaded_pdf == stored_signed_pdf
        integrity_message = (
            "PDF integrity check passed"
            if integrity_ok
            else "Uploaded PDF does not match stored original"
        )
    else:
        integrity_message = "Stored PDF unavailable for integrity check"

    stored_amount = float(record.get("amount", 0))
    if pdf_amount_value is not None:
        amount_ok = abs(pdf_amount_value - stored_amount) < 0.01
        if amount_ok:
            amount_message = f"Amount check passed (PDF shows ₹{pdf_amount_value:.2f}, matches stored record)"
        else:
            amount_message = f"Amount mismatch detected: PDF shows ₹{pdf_amount_value:.2f} but record is ₹{stored_amount:.2f}"
    else:
        amount_ok = False
        amount_message = "Amount value could not be read from the PDF"

    overall_ok = signature_ok and integrity_ok and amount_ok
    color = "#10b981" if overall_ok else "#ef4444"
    headline = "✅ Verification Passed" if overall_ok else "❌ Verification Failed"

    pdf_amount_display = (
        f"₹{pdf_amount_value:.2f}" if pdf_amount_value is not None else "Unavailable"
    )

    return f"""
    <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
    <h2 style="color: {color};">{headline}</h2>
    <p>Invoice: <strong>{invoice_no}</strong></p>
    <p>Tenant: <strong>{record.get('consumer_name', 'Unknown')}</strong></p>
        <p>Database Amount: <strong>₹{stored_amount:.2f}</strong></p>
        <p>PDF Amount: <strong>{pdf_amount_display}</strong></p>
    <div style="margin: 24px auto; max-width: 420px; text-align: left; background: #f1f5f9; padding: 18px 22px; border-radius: 12px;">
      <p style="margin: 0 0 10px; color: {'#065f46' if signature_ok else '#b91c1c'};">
        <strong>{'✔' if signature_ok else '✖'} {signature_message}</strong>
      </p>
      <p style="margin: 0; color: {'#065f46' if integrity_ok else '#b91c1c'};">
        <strong>{'✔' if integrity_ok else '✖'} {integrity_message}</strong>
      </p>
            <p style="margin: 10px 0 0; color: {'#065f46' if amount_ok else '#b91c1c'};">
                <strong>{'✔' if amount_ok else '✖'} {amount_message}</strong>
            </p>
    </div>
    <p>Created: <strong>{record.get('created_at', 'Unknown')}</strong></p>
    <a href="/" style="color: #2563eb;">← Back to main page</a>
    </body></html>
    """


@app.route("/verify", methods=["POST"])
def verify():
    # Accept multipart: file and signature hex
    file = request.files.get("file")
    sig_hex = request.form.get("signature")
    if not file or not sig_hex:
        return jsonify({"ok": False, "error": "file and signature required"}), 400
    data = file.read()
    signature = bytes.fromhex(sig_hex)
    ok = verify_bytes(data, signature)
    return jsonify({"ok": ok})


@app.route("/invoices/<invoice_no>/download")
def download_invoice(invoice_no: str):
    db.init_db()
    record = db.get_invoice(invoice_no)
    if not record or not record.get("signed_pdf"):
        abort(404)
    buffer = BytesIO(record["signed_pdf"])
    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{invoice_no}.pdf",
    )


if __name__ == "__main__":
    app.run(debug=True)
