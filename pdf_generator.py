from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle
from io import BytesIO
from datetime import datetime
from typing import Optional
from PIL import Image
import tempfile
import os


def _num_to_words_indian(n: int) -> str:
    """Simple converter for rupees (handles up to crores)."""
    units = [
        "",
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
        "Seven",
        "Eight",
        "Nine",
        "Ten",
        "Eleven",
        "Twelve",
        "Thirteen",
        "Fourteen",
        "Fifteen",
        "Sixteen",
        "Seventeen",
        "Eighteen",
        "Nineteen",
    ]
    tens = [
        "",
        "",
        "Twenty",
        "Thirty",
        "Forty",
        "Fifty",
        "Sixty",
        "Seventy",
        "Eighty",
        "Ninety",
    ]

    def two_digit_word(num):
        if num < 20:
            return units[num]
        else:
            return tens[num // 10] + (" " + units[num % 10] if num % 10 != 0 else "")

    def three_digit_word(num):
        result = ""
        if num >= 100:
            result += units[num // 100] + " Hundred"
            num %= 100
            if num > 0:
                result += " "
        if num > 0:
            result += two_digit_word(num)
        return result

    if n == 0:
        return "Zero"

    crores = n // 10000000
    n %= 10000000
    lakhs = n // 100000
    n %= 100000
    thousands = n // 1000
    n %= 1000
    hundreds = n

    result = ""
    if crores > 0:
        result += three_digit_word(crores) + " Crore"
        if lakhs > 0 or thousands > 0 or hundreds > 0:
            result += " "

    if lakhs > 0:
        result += three_digit_word(lakhs) + " Lakh"
        if thousands > 0 or hundreds > 0:
            result += " "

    if thousands > 0:
        result += three_digit_word(thousands) + " Thousand"
        if hundreds > 0:
            result += " "

    if hundreds > 0:
        result += three_digit_word(hundreds)

    return result.strip()


def create_receipt_pdf(
    previous: float,
    current: float,
    usage: float,
    rate: float,
    amount: float,
    consumer_name: str,
    consumer_address: str,
    from_date: str,
    to_date: str,
    previous_meter_image: Optional[bytes] = None,
    current_meter_image: Optional[bytes] = None,
    invoice_no: str = "INV001",
    signature_hex: Optional[str] = None,
) -> bytes:
    buffer = BytesIO()
    width, height = A4
    margin = 20 * mm
    c = canvas.Canvas(buffer, pagesize=A4)

    # Title
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin, height - margin, "ELECTRICITY BILL")

    # Consumer details
    y = height - margin - 30
    c.setFont("Helvetica-Bold", 12)
    c.drawString(margin, y, f"Invoice No: {invoice_no}")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(margin, y, f"Consumer Name: {consumer_name}")
    y -= 15
    c.drawString(margin, y, f"Address: {consumer_address}")
    y -= 15

    # Billing period
    c.drawString(margin, y, f"Billing Period: {from_date} to {to_date}")
    y -= 30

    # Usage details table with improved column widths
    data = [
        [
            "Description",
            "Previous (kWh)",
            "Current (kWh)",
            "Usage (kWh)",
            "Rate (INR/kWh)",
            "Amount (INR)",
        ],
        [
            "Energy consumption",
            f"{previous:.2f}",
            f"{current:.2f}",
            f"{usage:.2f}",
            f"{rate:.2f}",
            f"{amount:.2f}",
        ],
    ]

    # Better column widths to prevent overlapping
    # Total: 170mm available (210mm - 2*20mm margins)
    table = Table(
        data, colWidths=[60 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm]
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.black),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.black),
            ]
        )
    )

    table.wrapOn(c, width - margin * 2, height)
    table_y = y - 60
    table.drawOn(c, margin, table_y)

    # Add meter reading images with high quality
    image_y = table_y - 40
    if previous_meter_image or current_meter_image:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(margin, image_y, "Meter Reading Photos:")
        image_y -= 20

        # High quality image size
        img_width = 160
        img_height = 120

        if previous_meter_image:
            try:
                img = Image.open(BytesIO(previous_meter_image))
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.thumbnail((img_width, img_height), Image.Resampling.LANCZOS)

                with tempfile.NamedTemporaryFile(
                    suffix=".jpg", delete=False
                ) as temp_file:
                    img.save(temp_file.name, format="JPEG", quality=95, optimize=True)
                    temp_filename = temp_file.name

                c.drawInlineImage(
                    temp_filename,
                    margin,
                    image_y - img_height,
                    width=img_width,
                    height=img_height,
                )
                os.unlink(temp_filename)

                c.setFont("Helvetica", 8)
                c.drawString(margin, image_y - img_height - 12, "Previous Reading")
            except Exception:
                c.setFont("Helvetica", 8)
                c.drawString(margin, image_y - 20, "Previous image error")

        if current_meter_image:
            try:
                img = Image.open(BytesIO(current_meter_image))
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.thumbnail((img_width, img_height), Image.Resampling.LANCZOS)

                with tempfile.NamedTemporaryFile(
                    suffix=".jpg", delete=False
                ) as temp_file:
                    img.save(temp_file.name, format="JPEG", quality=95, optimize=True)
                    temp_filename = temp_file.name

                c.drawInlineImage(
                    temp_filename,
                    margin + img_width + 30,
                    image_y - img_height,
                    width=img_width,
                    height=img_height,
                )
                os.unlink(temp_filename)

                c.setFont("Helvetica", 8)
                c.drawString(
                    margin + img_width + 30,
                    image_y - img_height - 12,
                    "Current Reading",
                )
            except Exception:
                c.setFont("Helvetica", 8)
                c.drawString(
                    margin + img_width + 30, image_y - 20, "Current image error"
                )

        image_y -= img_height + 30
    else:
        image_y = table_y - 40

    # Totals and amount in words
    bottom_y = (
        image_y - 10 if (previous_meter_image or current_meter_image) else table_y - 50
    )
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(width - margin, bottom_y, f"Total (INR): {amount:.2f}")

    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))
    words = _num_to_words_indian(rupees)
    amount_words = (
        f"{words} Rupees" + (f" and {paise} Paise" if paise else "") + " Only"
    )

    c.setFont("Helvetica", 9)
    c.drawString(margin, bottom_y - 20, "Amount in words:")
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(margin + 110, bottom_y - 20, amount_words)

    # Signature
    c.setFont("Helvetica-Bold", 10)
    c.drawString(width - margin - 160, bottom_y - 60, "Konjengbam Bimolata Devi")
    c.setFont("Helvetica", 9)
    c.drawString(width - margin - 160, bottom_y - 80, "Authorized signatory")
    c.setFont("Helvetica", 8)
    c.drawString(width - margin - 160, bottom_y - 98, "Digitally signed")

    # Footer
    c.setFont("Helvetica", 8)
    c.drawString(
        margin,
        15 * mm,
        "This is a computer-generated bill. The attached signature can be verified.",
    )

    # Signature page if provided
    if signature_hex:
        c.showPage()
        c.setFont("Helvetica-Bold", 13)
        c.drawString(margin, height - margin, "Digital Signature")
        c.setFont("Helvetica", 9)
        c.drawString(margin, height - margin - 18, "Signature (hex):")

        sig_text = signature_hex
        wrap = 90
        y2 = height - margin - 36
        for i in range(0, len(sig_text), wrap):
            c.drawString(margin, y2, sig_text[i : i + wrap])
            y2 -= 10

        c.setFont("Helvetica", 8)
        c.drawString(
            margin,
            y2 - 10,
            "Verify by comparing this signature with the public key fingerprint.",
        )

    c.showPage()
    c.save()
    pdf = buffer.getvalue()
    buffer.close()
    return pdf
