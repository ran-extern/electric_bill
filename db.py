import sqlite3
from typing import Optional, Dict, List
import os

DB_PATH = "invoices.db"


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_no TEXT PRIMARY KEY,
            consumer_name TEXT,
            consumer_address TEXT,
            from_date TEXT,
            to_date TEXT,
            previous REAL,
            current REAL,
            usage REAL,
            rate REAL,
            amount REAL,
            previous_meter_image BLOB,
            current_meter_image BLOB,
            signature_hex TEXT,
            unsigned_pdf BLOB,
            signed_pdf BLOB,
            created_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def store_invoice(record: Dict):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT OR REPLACE INTO invoices (
            invoice_no, consumer_name, consumer_address, from_date, to_date, previous, current, usage, rate, amount, previous_meter_image, current_meter_image, signature_hex, unsigned_pdf, signed_pdf, created_at
        )
        VALUES (
            :invoice_no, :consumer_name, :consumer_address, :from_date, :to_date, :previous, :current, :usage, :rate, :amount, :previous_meter_image, :current_meter_image, :signature_hex, :unsigned_pdf, :signed_pdf, :created_at
        )
        """,
        record,
    )
    conn.commit()
    conn.close()


def get_invoice(invoice_no: str) -> Optional[Dict]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM invoices WHERE invoice_no = ?", (invoice_no,))
    row = c.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    # sqlite returns memoryview for BLOBs in some pythons; convert to bytes if needed
    if d.get("unsigned_pdf") is not None:
        d["unsigned_pdf"] = bytes(d["unsigned_pdf"])
    if d.get("signed_pdf") is not None:
        d["signed_pdf"] = bytes(d["signed_pdf"])
    if d.get("previous_meter_image") is not None:
        d["previous_meter_image"] = bytes(d["previous_meter_image"])
    if d.get("current_meter_image") is not None:
        d["current_meter_image"] = bytes(d["current_meter_image"])
    return d


def list_invoices(limit: Optional[int] = None) -> List[Dict]:
    """Return all invoices sorted by newest first without heavy BLOB columns."""
    conn = get_conn()
    c = conn.cursor()
    base_query = (
        "SELECT invoice_no, consumer_name, consumer_address, amount, from_date, to_date, created_at "
        "FROM invoices ORDER BY datetime(created_at) DESC"
    )
    if limit is not None:
        c.execute(base_query + " LIMIT ?", (limit,))
    else:
        c.execute(base_query)
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def delete_all_invoices() -> None:
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM invoices")
    conn.commit()
    conn.close()
