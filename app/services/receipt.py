"""Public acknowledgement. Keep private case fields out of this interface."""

from base64 import b64encode
from datetime import UTC, datetime, timedelta, timezone

from fpdf import FPDF


def receipt_pdf(ref: str, created_at: datetime) -> str:
    stamp = created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)
    local = stamp.astimezone(timezone(timedelta(hours=8)))
    pdf = FPDF(format=(148, 210))
    pdf.set_title("Pengesahan penerimaan aduan | MERU Connect")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    navy, blue, teal = (7, 29, 71), (20, 86, 151), (0, 112, 93)

    def line(y, text, size=11, color=navy, style="", family="Helvetica"):
        pdf.set_text_color(*color)
        pdf.set_font(family, style, size)
        pdf.text(13, y, text)

    pdf.set_fill_color(*navy)
    pdf.rect(0, 0, 149, 34, "F")
    line(15, "MERU CONNECT", 16, (255, 255, 255), "B")
    line(24, "JAWATANKUASA PENDUDUK MBDK N42B MERU", 9, (189, 219, 248))
    line(51, "Pengesahan penerimaan aduan", 19, navy, "B")
    line(62, "Aduan anda telah direkodkan.", 12, teal, "B")
    pdf.set_fill_color(239, 246, 253)
    pdf.rect(9, 73, 130, 47, "F")
    line(83, "NOMBOR RUJUKAN ADUAN", 9, blue, "B")
    line(94, ref, 17, navy, "B", "Courier")
    line(107, "TARIKH DAN MASA DITERIMA", 9, blue, "B")
    line(115, local.strftime("%d/%m/%Y   %H:%M") + "  (Waktu Malaysia)")
    line(138, "Cara menyemak status", 13, navy, "B")
    line(148, "1.  Buka halaman Semak Aduan di MERU Connect.")
    line(157, "2.  Masukkan nombor rujukan dan nombor telefon yang")
    line(164, "     digunakan semasa menghantar aduan.")
    line(176, "connect-flame-zeta.vercel.app/aduan/status", 11, blue, "B")
    pdf.link(13, 170, 86, 9, "https://connect-flame-zeta.vercel.app/aduan/status")
    pdf.set_draw_color(205, 220, 232)
    pdf.line(13, 187, 135, 187)
    line(196, "Simpan untuk rujukan anda. Kongsi hanya dengan pihak yang dipercayai.", 9)
    return b64encode(pdf.output()).decode("ascii")
