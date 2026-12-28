from fpdf import FPDF


def generate_report_pdf(title: str, rows: list[dict], output_path: str) -> str:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(5)
    pdf.set_font("Helvetica", size=10)
    for row in rows:
        line = " | ".join(str(v) for v in row.values())
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(output_path)
    return output_path
