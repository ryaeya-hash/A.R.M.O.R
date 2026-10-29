from io import BytesIO
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

NAVY, AMBER, GREY = HexColor("#0b2545"), HexColor("#f5a623"), HexColor("#64748b")


def build_ticket_pdf(ticket, passenger, train_number: str = "", issued_by: str | None = None,
                     second_train_number: str = "") -> bytes:
    buf = BytesIO()
    w, h = 105 * mm, 165 * mm
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"Ticket {ticket.ticket_code}")

    # header
    c.setFillColor(NAVY)
    c.rect(0, h - 26 * mm, w, 26 * mm, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(8 * mm, h - 13 * mm, "A.R.M.O.R")
    c.setFillColor(AMBER)
    c.setFont("Helvetica", 7.5)
    c.drawString(8 * mm, h - 19 * mm, "AI Railway Monitoring and Offence Recognition")
    c.setFillColor(AMBER)
    c.rect(0, h - 28 * mm, w, 2 * mm, fill=1, stroke=0)

    # route
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(8 * mm, h - 40 * mm, f"{ticket.source}")
    c.setFont("Helvetica", 9)
    c.setFillColor(GREY)
    c.drawString(8 * mm, h - 46 * mm,
                 f"via {ticket.change_station}" if ticket.change_station else "to")
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(8 * mm, h - 54 * mm, f"{ticket.destination}")

    rows = [
        ("Ticket ID", ticket.ticket_code),
        ("Passenger", f"{passenger.name} ({passenger.passenger_code})"),
        ("Line / Train", f"{ticket.line or '-'}  #{train_number}" + (f" then #{second_train_number}" if second_train_number else "")),
        ("Date", ticket.journey_date.strftime("%d %b %Y")),
        ("Departs / Arrives", f"{ticket.dep_time or '-'}  /  {ticket.arr_time or '-'}"),
        ("Class / Type", f"{ticket.travel_class.title()} class, {ticket.ticket_type}"),
        ("Fare", f"Rs. {ticket.fare:.2f}  ({ticket.payment_mode}, {ticket.payment_status})"),
        ("Valid until", ticket.valid_until.strftime("%d %b %Y, %H:%M") if ticket.valid_until else "-"),
    ]
    y = h - 66 * mm
    for label, value in rows:
        c.setFillColor(GREY)
        c.setFont("Helvetica", 7)
        c.drawString(8 * mm, y, label.upper())
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(8 * mm, y - 4.2 * mm, str(value)[:48])
        y -= 10.5 * mm

    # QR code
    size = 32 * mm
    widget = qr.QrCodeWidget(ticket.ticket_code)
    b = widget.getBounds()
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, w - size - 8 * mm, 22 * mm)

    # footer
    c.setStrokeColor(AMBER)
    c.setDash(2, 2)
    c.line(6 * mm, 17 * mm, w - 6 * mm, 17 * mm)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 7)
    c.drawString(8 * mm, 13.5 * mm, "Please board the train within 1 hour of booking.")
    c.setFillColor(GREY)
    c.setFont("Helvetica", 6.5)
    c.drawString(8 * mm, 10 * mm, "Keep this ticket until you leave the station. It may be checked by staff or cameras.")
    if issued_by:
        c.drawString(8 * mm, 6.5 * mm, f"Issued at the ticket counter by {issued_by}")
    c.showPage()
    c.save()
    return buf.getvalue()
