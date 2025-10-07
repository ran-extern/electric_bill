from flask import Flask, render_template, request, send_file, jsonify
from io import BytesIO
from pdf_generator import create_receipt_pdf
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15
from Crypto.Hash import SHA256
from pypdf import PdfReader, PdfWriter
import os
import time
import db
from datetime import datetime

app = Flask(__name__)

PRIVATE_KEY_PATH = "keys/private.pem"
PUBLIC_KEY_PATH = "keys/public.pem"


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


@app.route("/generate", methods=["POST"])
def generate():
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
    # Accept multipart: invoice_no and file (optional)
    invoice_no = request.form.get("invoice_no")
    file = request.files.get("file")
    if not invoice_no:
        return (
            f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>Invoice number is required</p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """,
            400,
        )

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

    # If file provided, verify signature against the file bytes; otherwise, just return stored signature
    if file:
        pdf_bytes = file.read()
        sig = bytes.fromhex(stored_sig)
        ok = verify_bytes(pdf_bytes, sig)
        status = "✅ Valid" if ok else "❌ Invalid"
        color = "#10b981" if ok else "#ef4444"
        return f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: {color};">{status} Signature</h2>
        <p>Invoice: <strong>{invoice_no}</strong></p>
        <p>Consumer: <strong>{record.get('consumer_name', 'Unknown')}</strong></p>
        <p>Amount: <strong>₹{record.get('amount', 0):.2f}</strong></p>
        <p>Signature verification: <strong>{'PASSED' if ok else 'FAILED'}</strong></p>
        <a href="/" style="color: #2563eb;">← Back to main page</a>
        </body></html>
        """
    else:
        # verify stored unsigned_pdf against stored signature as a canonical check
        if record.get("unsigned_pdf"):
            unsigned = record.get("unsigned_pdf")
            ok = verify_bytes(unsigned, bytes.fromhex(stored_sig))
            status = "✅ Valid" if ok else "❌ Invalid"
            color = "#10b981" if ok else "#ef4444"
            return f"""
            <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
            <h2 style="color: {color};">{status} Invoice Record</h2>
            <p>Invoice: <strong>{invoice_no}</strong></p>
            <p>Consumer: <strong>{record.get('consumer_name', 'Unknown')}</strong></p>
            <p>Amount: <strong>₹{record.get('amount', 0):.2f}</strong></p>
            <p>Created: <strong>{record.get('created_at', 'Unknown')}</strong></p>
            <p>Stored signature verification: <strong>{'PASSED' if ok else 'FAILED'}</strong></p>
            <a href="/" style="color: #2563eb;">← Back to main page</a>
            </body></html>
            """
        return f"""
        <html><body style="font-family: system-ui; padding: 40px; text-align: center;">
        <h2 style="color: #ef4444;">❌ Error</h2>
        <p>No file provided and no stored PDF found for verification</p>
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


if __name__ == "__main__":
    app.run(debug=True)
