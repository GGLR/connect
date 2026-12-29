"""In-memory A4 reports for authorised complaint handlers."""

from datetime import UTC, datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from font_roboto import Roboto, RobotoBold
from fpdf import FPDF
from PIL import Image

from app.services.intake import CATEGORIES, STATES

NAVY = (18, 46, 65)
MUTED = (73, 99, 114)
ORANGE = (208, 74, 12)
PAPER = (240, 245, 248)
KL = ZoneInfo("Asia/Kuala_Lumpur")
END = 275


def local(t):
    if not t:
        return "—"
    return t.replace(tzinfo=t.tzinfo or UTC).astimezone(KL).strftime("%d/%m/%Y   %H:%M")


class Report(FPDF):
    def __init__(self, ref, limited):
        super().__init__(format="A4")
        self.add_font("R", "", Roboto)
        self.add_font("R", "B", RobotoBold)
        self.set_margins(17, 32, 17)
        self.set_auto_page_break(False)
        self.ref = ref
        self.limited = limited
        self.created = local(datetime.now(UTC))
        self.set_title("Laporan aduan | " + ref)
        self.set_author("MERU CONNECT")
        self.add_page()

    def put(self, x, y, s, size=10, bold=False, color=NAVY):
        self.set_font("R", "B" if bold else "", size)
        self.set_text_color(*color)
        self.text(x, y, s)

    def rule(self, y):
        self.set_draw_color(211, 223, 230)
        self.set_line_width(0.25)
        self.line(17, y, 193, y)

    def header(self):
        self.set_fill_color(244, 93, 0)
        self.rect(17, 11, 12, 12, style="F", round_corners=True, corner_radius=2.5)
        self.set_draw_color(255, 255, 255)
        self.set_line_width(0.9)
        self.polyline([(20.35, 19.6), (20.35, 15.3), (23, 17.8), (25.65, 15.3), (25.65, 19.6)])
        self.set_fill_color(255, 201, 0)
        for x, y in [(20.35, 15.3), (23, 17.8), (25.65, 15.3)]:
            self.ellipse(x - 0.85, y - 0.85, 1.7, 1.7, style="F")
        self.put(33, 16, "MERU CONNECT", 13, True)
        self.put(33, 21.5, "Taman Meru Indah dan Meru, Klang", 8.5, False, MUTED)
        self.put(125, 15, "NO. RUJUKAN", 8, True, ORANGE)
        self.put(125, 21.5, self.ref, 9.5, True)
        self.rule(27)
        self.set_y(34)

    def footer(self):
        self.rule(280)
        self.put(17, 286, "TERHAD" if self.limited else "SULIT   /   REKOD PENUH", 8, True, ORANGE)
        self.put(72, 286, "Dijana pada " + self.created + " MYT", 8, False, MUTED)
        self.put(163, 286, f"Halaman {self.page_no()}", 8, True)

    def room(self, h):
        if self.y + h > END:
            self.add_page()

    def heading(self, title, need=10):
        self.room(12 + need)
        self.set_fill_color(*ORANGE)
        self.rect(17, self.y, 1.1, 5, "F")
        self.put(21, self.y + 4, title, 12, True)
        self.ln(9)

    def wrap(self, s, width, size=10):
        self.set_font("R", "", size)
        self.set_x(17)
        s = str(s).replace("→", "ke").replace("\t", "    ")
        s = "".join(
            ch if ch == "\n" or ord(ch) in self.current_font.cmap else f"[U+{ord(ch):04X}]"
            for ch in s.replace("\r", "")
        )
        return self.multi_cell(
            width, 5, str(s).replace("\t", "    "), align="L", dry_run=True, output="LINES"
        ) or [""]

    def field(self, label, value):
        lines = self.wrap(value, 130)
        h = 5 * len(lines) + 3.5
        self.room(h)
        self.put(17, self.y + 4, label, 9, True, MUTED)
        for line in lines:
            self.put(62, self.y + 4, line)
            self.ln(5)
        self.ln(3.5)

    def paragraph(self, s, title):
        for line in self.wrap(s, 176, 10.5):
            if self.y + 5.5 > END:
                self.add_page()
                self.heading(title + " (sambungan)")
            self.put(17, self.y + 4, line, 10.5)
            self.ln(5.5)
        self.ln(4)

    def picture(self, data, number, total):
        with Image.open(BytesIO(data)) as im:
            width, height = im.size
        self.heading(f"Gambar aduan {number} daripada {total}", 85)
        # Fit a portrait or landscape photo in the remaining space without cropping.
        ratio = min(172 / width, min(96 if total > 1 else 112, END - self.y - 4) / height)
        w, h = width * ratio, height * ratio
        self.set_fill_color(*PAPER)
        self.rect(17, self.y, 176, h + 4, "F")
        self.image(BytesIO(data), x=(210 - w) / 2, y=self.y + 2, w=w, h=h)
        self.ln(h + 11)


def render(c, history, alert, photos, limited):
    pdf = Report(c.reference_number, limited)
    pdf.put(17, 41, "Laporan aduan", 23, True)
    pdf.put(17, 48, "Salinan perkongsian" if limited else "Rekod pentadbiran", 10, False, MUTED)
    pdf.set_fill_color(*PAPER)
    pdf.rect(17, 54, 176, 20, "F")
    category = CATEGORIES.get(c.category.name, "Lain-lain") if c.category else "Lain-lain"
    for x, label, value in [
        (22, "KATEGORI", category),
        (77, "STATUS", STATES.get(c.status, c.status)),
        (133, "DITERIMA (MYT)", local(c.created_at)),
    ]:
        pdf.put(x, 61, label, 8, True, MUTED)
        pdf.put(x, 69, value, 11, True)
    pdf.set_y(82)
    if not limited:
        pdf.heading("Maklumat pengadu")
        pdf.field("Nama", c.name)
        pdf.field("Telefon", c.phone)
        pdf.field(
            "Persetujuan", "Diberikan untuk pengurusan aduan" if c.consent else "Tidak diberikan"
        )
        pdf.ln(3)
    pdf.heading("Butiran aduan")
    pdf.field("Lokasi", c.location)
    pdf.field(
        "Kemas kini terakhir",
        local(max(c.updated_at, history[0][0].created_at) if history else c.updated_at),
    )
    if c.due_date:
        pdf.field("Tarikh sasaran", local(c.due_date))
    if c.closed_at:
        pdf.field("Tarikh ditutup", local(c.closed_at))
    pdf.ln(2)
    pdf.heading("Keterangan pengadu")
    pdf.paragraph(c.description, "Keterangan pengadu")
    if not photos:
        pdf.field("Gambar", "Tiada gambar dilampirkan.")
    for number, data in enumerate(photos, 1):
        pdf.picture(data, number, len(photos))
    if not limited:
        pdf.ln(3)
        pdf.heading("Sejarah tindakan", 19)
        for entry, who in history:
            pdf.room(18)
            pdf.rule(pdf.y)
            pdf.ln(2)
            pdf.field(local(entry.created_at), who or "Pentadbir")
            pdf.paragraph(entry.note, "Sejarah tindakan")
        if not history:
            pdf.field(local(c.created_at), "Aduan diterima. Belum ada catatan tindakan.")
        if alert:
            pdf.ln(2)
            pdf.heading("Notifikasi e-mel")
            state = {
                "sent": "Dihantar",
                "failed": "Gagal",
                "pending": "Menunggu",
                "sending": "Sedang dihantar",
            }.get(alert.state, alert.state)
            pdf.field(
                "Status",
                f"{state}   /   {alert.attempts} percubaan   /   {local(alert.updated)} MYT",
            )
    return bytes(pdf.output())
