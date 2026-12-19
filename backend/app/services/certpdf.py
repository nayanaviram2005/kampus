"""Render an issued certificate as a one-page A4 PDF carrying the verification QR."""

from datetime import datetime
from io import BytesIO

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

VIOLET = HexColor("#3a2a9a")
GREY = HexColor("#6b6890")


def _lines(c: canvas.Canvas, text: str, x: float, y: float, width: float, size: int) -> float:
    words, line = text.split(), ""
    for w in words:
        trial = f"{line} {w}".strip()
        if c.stringWidth(trial, "Helvetica", size) > width and line:
            c.drawString(x, y, line)
            y -= size * 1.5
            line = w
        else:
            line = trial
    if line:
        c.drawString(x, y, line)
        y -= size * 1.5
    return y


def _wording(doc: dict) -> str:
    who = (
        f"{doc['student']} (Registration No. {doc['registration_no']}) "
        f"is a student of {doc.get('programme') or 'the college'}"
        f"{', ' + doc['branch'] if doc.get('branch') else ''}"
        f"{', batch ' + doc['batch'] if doc.get('batch') else ''}"
    )
    kind, purpose = doc.get("type"), doc["purpose"]
    if kind == "conduct":
        return (
            f"This is to certify that {who}. During the period of study, the conduct and "
            f"character of the student have been found satisfactory. Issued for: {purpose}."
        )
    if kind == "internship_noc":
        return (
            f"This is to certify that {who}. The college has no objection to the student "
            f"undertaking an internship as follows: {purpose}."
        )
    if kind == "transfer":
        return (
            f"This is to certify that {who}, has cleared all dues to the college and is "
            f"permitted to leave. Reason: {purpose}."
        )
    if kind == "study_letter":
        return (
            f"This is to certify that {who}, and is presently pursuing the course. This "
            f"letter is issued at the request of the student for: {purpose}."
        )
    return (
        f"This is to certify that {who}. This certificate is issued for the purpose of: {purpose}."
    )


def _letterhead(c: canvas.Canvas, doc: dict, verify_url: str) -> None:
    """College letterhead with the signing block: for letters the Principal signs."""
    w, h = A4
    c.setFillColor(VIOLET)
    c.rect(0, h - 28, w, 28, fill=1, stroke=0)
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(w / 2, h - 66, (doc.get("college") or "Campus").upper())
    c.setFont("Helvetica", 10)
    c.setFillColor(GREY)
    c.drawCentredString(
        w / 2, h - 82, "Affiliated to Biju Patnaik University of Technology, Odisha"
    )
    c.setStrokeColor(VIOLET)
    c.setLineWidth(1.2)
    c.line(48, h - 94, w - 48, h - 94)
    issued = datetime.fromisoformat(doc["issued_at"]).strftime("%d %B %Y")
    c.setFillColor(HexColor("#222222"))
    c.setFont("Helvetica", 10)
    c.drawString(60, h - 118, f"Ref. No.: {doc['certificate_no']}")
    c.drawRightString(w - 60, h - 118, f"Date: {issued}")
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(VIOLET)
    c.drawCentredString(w / 2, h - 160, doc["title"].split(" (")[0].upper())
    c.setFont("Helvetica", 12)
    c.setFillColor(HexColor("#222222"))
    y = _lines(c, _wording(doc), 72, h - 200, w - 144, 12)
    if doc.get("valid_until"):
        c.setFont("Helvetica-Oblique", 10)
        c.drawString(72, y - 8, f"This letter is valid until {doc['valid_until']}.")
    # signing block
    c.setFont("Helvetica", 10)
    c.setStrokeColor(GREY)
    c.line(w - 230, 170, w - 60, 170)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(w - 230, 154, doc.get("signed_by") or "")
    c.setFont("Helvetica", 10)
    c.drawString(w - 230, 140, doc.get("signed_title") or "Principal")
    c.drawString(w - 230, 126, (doc.get("college") or "")[:36])
    c.setStrokeColor(VIOLET)
    c.circle(120, 150, 34)
    c.setFont("Helvetica", 7)
    c.setFillColor(VIOLET)
    c.drawCentredString(120, 148, "SEAL")
    qr = QrCodeWidget(verify_url)
    x0, y0, x1, y1 = qr.getBounds()
    size = 80
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(qr)
    renderPDF.draw(d, c, 60, 50)
    c.setFillColor(GREY)
    c.setFont("Helvetica", 8)
    c.drawString(150, 80, "Electronically issued. Scan the code, or open the address below,")
    c.drawString(150, 68, "to check that this letter is genuine and has not been withdrawn.")
    c.drawString(150, 56, verify_url[:80])


def render(doc: dict, verify_url: str) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"{doc['title']} {doc['certificate_no']}")
    w, h = A4
    if doc.get("letterhead"):
        _letterhead(c, doc, verify_url)
        c.showPage()
        c.save()
        return buf.getvalue()
    c.setStrokeColor(VIOLET)
    c.setLineWidth(2)
    c.rect(28, 28, w - 56, h - 56)
    c.setLineWidth(0.5)
    c.rect(34, 34, w - 68, h - 68)

    c.setFillColor(VIOLET)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(w / 2, h - 90, (doc.get("college") or "Campus").upper())
    c.setFont("Helvetica", 11)
    c.setFillColor(GREY)
    c.drawCentredString(w / 2, h - 110, "Biju Patnaik University of Technology, Odisha")
    c.setFillColor(VIOLET)
    c.setFont("Helvetica-Bold", 22)
    c.drawCentredString(w / 2, h - 170, doc["title"].upper())

    c.setFillColor(HexColor("#222222"))
    c.setFont("Helvetica", 12)
    y = h - 230
    body = (
        f"This is to certify that {doc['student']} (Registration No. {doc['registration_no']}) "
        f"is a student of {doc.get('programme') or 'the college'}"
        f"{', ' + doc['branch'] if doc.get('branch') else ''}"
        f"{', batch ' + doc['batch'] if doc.get('batch') else ''}. "
        f"This certificate is issued for the purpose of: {doc['purpose']}."
    )
    y = _lines(c, body, 72, y, w - 144, 12)
    y -= 12
    c.setFont("Helvetica", 10)
    c.setFillColor(GREY)
    issued = datetime.fromisoformat(doc["issued_at"]).strftime("%d %B %Y")
    c.drawString(72, y, f"Certificate No.: {doc['certificate_no']}")
    c.drawString(72, y - 16, f"Issued on: {issued}")
    c.drawString(72, y - 32, f"Copies: {doc.get('copies', 1)}")

    qr = QrCodeWidget(verify_url)
    x0, y0, x1, y1 = qr.getBounds()
    size = 110
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(qr)
    renderPDF.draw(d, c, w - 72 - size, 90)
    c.setFont("Helvetica", 8)
    c.drawRightString(w - 72, 78, "Scan to verify this certificate")
    c.drawString(72, 90, "Issued electronically. Genuineness can be checked at:")
    c.drawString(72, 78, verify_url[:90])
    c.showPage()
    c.save()
    return buf.getvalue()


def render_receipt(r: dict, verify_url: str) -> bytes:
    """A one-page fee receipt: who paid what for which fee, with the verification QR."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Receipt {r['receipt_no']}")
    w, h = A4
    c.setStrokeColor(VIOLET)
    c.setLineWidth(1.5)
    c.rect(36, h / 2 - 20, w - 72, h / 2 - 56)
    c.setFillColor(VIOLET)
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(w / 2, h - 90, (r.get("college") or "Campus").upper())
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(w / 2, h - 112, "FEE RECEIPT")
    c.setFillColor(HexColor("#222222"))
    c.setFont("Helvetica", 11)
    rows = [
        ("Receipt no.", r["receipt_no"]),
        ("Date", datetime.fromisoformat(r["paid_at"]).strftime("%d %B %Y, %I:%M %p")),
        ("Student", f"{r['student']} ({r['registration_no']})"),
        ("Fee", r["head"]),
        ("Amount", f"Rs {r['amount']:,}"),
        ("Mode", r["mode"].upper() + (f"  ref {r['txn_ref']}" if r.get("txn_ref") else "")),
    ]
    if r.get("paid_by"):
        rows.append(("Paid by", r["paid_by"]))
    if r["status"] == "reversed":
        rows.append(("Status", "REVERSED - NOT VALID"))
    y = h - 150
    for k, v in rows:
        c.setFillColor(GREY)
        c.drawString(60, y, k)
        c.setFillColor(HexColor("#222222"))
        c.drawString(160, y, str(v))
        y -= 20
    qr = QrCodeWidget(verify_url)
    x0, y0, x1, y1 = qr.getBounds()
    size = 90
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(qr)
    renderPDF.draw(d, c, w - 60 - size, h / 2 - 8)
    c.setFont("Helvetica", 8)
    c.setFillColor(GREY)
    c.drawString(60, h / 2 - 8, "Computer generated. Scan the code to check this receipt.")
    c.showPage()
    c.save()
    return buf.getvalue()
