from collections import Counter

from app.services.complaint_report import ORANGE, Report


def report(rows, label):
    pdf = Report("JKP N42B / " + label, True)
    pdf.set_title("JKP N42B | " + label)
    pdf.put(17, 44, "Rekod JKP N42B", 22, True)
    pdf.put(17, 52, f"{label}   /   {len(rows)} catatan diterbitkan", 11, True, ORANGE)
    pdf.set_y(62)
    pdf.heading("Pecahan mengikut kategori")
    for key, count in Counter(r.category for r in rows).most_common():
        pdf.paragraph(f"{key}   ·   {count}", "Kategori")
    for i, row in enumerate(rows, 1):
        pdf.heading(f"{i:02}   /   {row.day:%d.%m.%Y}", 25)
        if row.display_title:
            pdf.paragraph(row.display_title, "Tajuk")
        if row.location:
            pdf.paragraph(row.location, "Lokasi")
        pdf.paragraph(row.body, "Catatan")
        pdf.room(12)
        pdf.put(17, pdf.y + 4, "Lihat hantaran di Facebook", 10, True, ORANGE)
        pdf.link(17, pdf.y, 55, 6, row.source)
        pdf.ln(12)
    return bytes(pdf.output())
