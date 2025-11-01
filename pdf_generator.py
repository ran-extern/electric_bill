from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle
from io import BytesIO
from datetime import datetime
from typing import Optional
from PIL import Image, ImageOps, ImageEnhance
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
    previous_meter_rotation: int = 0,
    current_meter_rotation: int = 0,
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

    # Tenant details
    y = height - margin - 30
    c.setFont("Helvetica-Bold", 12)
    c.drawString(margin, y, f"Invoice No: {invoice_no}")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(margin, y, f"Tenant Name: {consumer_name}")
    y -= 15
    c.drawString(margin, y, f"Address: {consumer_address}")
    y -= 15

    # Billing period
    c.drawString(margin, y, f"Billing Period: {from_date} to {to_date}")
    y -= 30

    # Usage details table with dynamic column widths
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

    # Calculate dynamic column widths based on actual content width
    # Use ReportLab's stringWidth for accurate measurement
    from reportlab.pdfbase.pdfmetrics import stringWidth

    num_columns = len(data[0])
    text_widths = []
    for col_idx in range(num_columns):
        max_width = 0
        for row_idx in range(len(data)):
            cell_text = str(data[row_idx][col_idx])
            font_name = "Helvetica-Bold" if row_idx == 0 else "Helvetica"
            text_width = stringWidth(cell_text, font_name, 10)
            max_width = max(max_width, text_width)
        text_widths.append(max_width)

    base_padding = 10  # desired padding on each side (points)
    min_padding = 4  # minimum padding allowed on each side (points)

    # Initial desired widths include padding on both sides
    desired_widths = [w + 2 * base_padding for w in text_widths]
    available_width_pts = (width - margin * 2) - 12  # safety margin

    if sum(desired_widths) <= available_width_pts:
        col_widths_pts = desired_widths
        per_column_padding = [base_padding] * num_columns
    else:
        # Try reducing padding uniformly until it fits, but never below min_padding
        per_column_padding = [base_padding] * num_columns
        col_widths_pts = desired_widths[:]

        def total_width(paddings):
            return sum(tw + 2 * pad for tw, pad in zip(text_widths, paddings))

        while total_width(per_column_padding) > available_width_pts and any(
            pad > min_padding for pad in per_column_padding
        ):
            excess = total_width(per_column_padding) - available_width_pts
            adjustable = [
                i for i, pad in enumerate(per_column_padding) if pad > min_padding
            ]
            if not adjustable:
                break
            reduction_per_col = min(
                1.0,  # reduce in 1pt increments
                min(per_column_padding[i] - min_padding for i in adjustable),
            )
            for idx in adjustable:
                per_column_padding[idx] -= reduction_per_col
            # loop again until width fits or paddings reach minimum

        col_widths_pts = [
            tw + 2 * pad for tw, pad in zip(text_widths, per_column_padding)
        ]

        # If still too wide, scale columns proportionally but keep at least minimal padding
        total_width_pts = sum(col_widths_pts)
        if total_width_pts > available_width_pts:
            scale_factor = available_width_pts / total_width_pts
            col_widths_pts = []
            for tw, pad in zip(text_widths, per_column_padding):
                scaled_width = (tw + 2 * pad) * scale_factor
                min_allowed = tw + 2 * min_padding
                if scaled_width < min_allowed:
                    scaled_width = min_allowed
                col_widths_pts.append(scaled_width)
            # Recompute padding to match final widths (ensure consistency)
            per_column_padding = [
                max(min_padding, (width_pts - tw) / 2)
                for width_pts, tw in zip(col_widths_pts, text_widths)
            ]

    table = Table(data, colWidths=col_widths_pts)

    # Build table style with per-column padding to guarantee spacing
    table_style_commands = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
        ("ALIGN", (0, 1), (0, -1), "LEFT"),  # description column left aligned
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, 0), "LEFT"),  # header for first column
        ("ALIGN", (1, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.black),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.black),
    ]

    for idx, pad in enumerate(per_column_padding):
        table_style_commands.append(("LEFTPADDING", (idx, 0), (idx, -1), pad))
        table_style_commands.append(("RIGHTPADDING", (idx, 0), (idx, -1), pad))

    table.setStyle(TableStyle(table_style_commands))

    table.wrapOn(c, width - margin * 2, height)
    table_y = y - 60
    table.drawOn(c, margin, table_y)

    # Add meter reading images with high quality
    image_y = table_y - 40
    if previous_meter_image or current_meter_image:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(margin, image_y, "Meter Reading Photos:")
        image_y -= 20

        # High quality image size - optimized for PDF layout
        img_width = 200

        if previous_meter_image:
            try:
                # Get original image and resize to fit within PDF boundaries
                img = Image.open(BytesIO(previous_meter_image))
                img = ImageOps.exif_transpose(img)
                rotation = previous_meter_rotation % 360
                if rotation:
                    img = img.rotate(-rotation, expand=True)

                original_width, original_height = img.size

                # Calculate maximum dimensions that fit in PDF (left side)
                # Increased size for better readability
                max_width = (
                    width - margin * 2
                ) // 2 - 15  # Half page width minus spacing
                max_height = 200  # Increased height limit for better quality

                # Calculate scaling to maintain aspect ratio
                width_scale = max_width / original_width
                height_scale = max_height / original_height
                scale = min(width_scale, height_scale, 1.0)  # Don't upscale

                # Calculate final dimensions
                final_width = max(1, int(round(original_width * scale)))
                final_height = max(1, int(round(original_height * scale)))

                # Resize image only if necessary, using highest quality resampling
                if scale < 1.0:
                    # Use LANCZOS for highest quality downsampling
                    img = img.resize(
                        (final_width, final_height), Image.Resampling.LANCZOS
                    )

                # Enhance image sharpness for better meter reading visibility
                enhancer = ImageEnhance.Sharpness(img)
                img = enhancer.enhance(1.5)  # Increase sharpness by 50%

                # Enhance contrast for better text visibility
                contrast = ImageEnhance.Contrast(img)
                img = contrast.enhance(1.2)  # Increase contrast by 20%

                # Create temporary file with no compression for maximum quality
                with tempfile.NamedTemporaryFile(
                    suffix=".png", delete=False
                ) as temp_file:
                    img.save(temp_file.name, format="PNG", compress_level=0)
                    temp_filename = temp_file.name

                c.drawInlineImage(
                    temp_filename,
                    margin,
                    image_y - final_height,
                    width=final_width,
                    height=final_height,
                )
                os.unlink(temp_filename)
                img.close()

                c.setFont("Helvetica", 8)
                c.drawString(margin, image_y - final_height - 12, "Previous Reading")
            except Exception:
                c.setFont("Helvetica", 8)
                c.drawString(margin, image_y - 20, "Previous image error")

        if current_meter_image:
            try:
                # Get original image and resize to fit within PDF boundaries
                img = Image.open(BytesIO(current_meter_image))
                img = ImageOps.exif_transpose(img)
                rotation = current_meter_rotation % 360
                if rotation:
                    img = img.rotate(-rotation, expand=True)

                original_width, original_height = img.size

                # Calculate maximum dimensions that fit in PDF (right side)
                # Increased size for better readability
                max_width = (
                    width - margin * 2
                ) // 2 - 15  # Half page width minus spacing
                max_height = 200  # Increased height limit for better quality

                # Calculate scaling to maintain aspect ratio
                width_scale = max_width / original_width
                height_scale = max_height / original_height
                scale = min(width_scale, height_scale, 1.0)  # Don't upscale

                # Calculate final dimensions
                final_width = max(1, int(round(original_width * scale)))
                final_height = max(1, int(round(original_height * scale)))

                # Resize image only if necessary, using highest quality resampling
                if scale < 1.0:
                    # Use LANCZOS for highest quality downsampling
                    img = img.resize(
                        (final_width, final_height), Image.Resampling.LANCZOS
                    )

                # Enhance image sharpness for better meter reading visibility
                enhancer = ImageEnhance.Sharpness(img)
                img = enhancer.enhance(1.5)  # Increase sharpness by 50%

                # Enhance contrast for better text visibility
                contrast = ImageEnhance.Contrast(img)
                img = contrast.enhance(1.2)  # Increase contrast by 20%

                # Create temporary file with no compression for maximum quality
                with tempfile.NamedTemporaryFile(
                    suffix=".png", delete=False
                ) as temp_file:
                    img.save(temp_file.name, format="PNG", compress_level=0)
                    temp_filename = temp_file.name

                # Position current image on the right side
                current_x = width - margin - final_width

                c.drawInlineImage(
                    temp_filename,
                    current_x,
                    image_y - final_height,
                    width=final_width,
                    height=final_height,
                )
                os.unlink(temp_filename)
                img.close()

                c.setFont("Helvetica", 8)
                c.drawString(
                    current_x,
                    image_y - final_height - 12,
                    "Current Reading",
                )
            except Exception:
                c.setFont("Helvetica", 8)
                c.drawString(
                    margin + img_width + 20, image_y - 20, "Current image error"
                )

        # Adjust spacing based on maximum allowed image height
        max_image_height = 200  # Maximum height we allow for images
        image_y -= max_image_height + 40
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

    # Signature and digital signature details
    signature_line_y = bottom_y - 60

    c.setFont("Helvetica-Bold", 10)
    c.drawString(width - margin - 160, signature_line_y, "Konjengbam Bimolata Devi")
    c.setFont("Helvetica", 9)
    c.drawString(width - margin - 160, signature_line_y - 20, "Authorized signatory")
    c.setFont("Helvetica", 8)
    c.drawString(width - margin - 160, signature_line_y - 38, "Digitally signed")

    if signature_hex:
        c.setFont("Helvetica-Bold", 10)
        digital_y = signature_line_y - 70
        if digital_y < 60:
            digital_y = 60
        c.drawString(margin, digital_y, "Digital Signature (hex):")
        c.setFont("Helvetica", 8)
        wrap = 90
        y_sig = digital_y - 14
        for i in range(0, len(signature_hex), wrap):
            c.drawString(margin, y_sig, signature_hex[i : i + wrap])
            y_sig -= 9
        c.drawString(
            margin,
            y_sig - 12,
            "Verify this signature using the public key fingerprint.",
        )

    # Footer
    c.setFont("Helvetica", 8)
    c.drawString(
        margin,
        15 * mm,
        "This is a computer-generated bill. The attached signature can be verified.",
    )

    c.showPage()
    c.save()
    pdf = buffer.getvalue()
    buffer.close()
    return pdf
