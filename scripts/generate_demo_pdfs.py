"""Regenerate fictional fee schedules and three image-only OCR exercises."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet

ROOT = Path(__file__).resolve().parents[1] / "data"
STYLES = getSampleStyleSheet()


def fee_pdf(name, version, date, rows):
    title = "FinServe Personal Loan Fee Schedule"
    intro = [
        Paragraph(title, STYLES["Title"]),
        Paragraph(f"Fictional FinServe Capital portfolio policy. Version {version}. Effective {date}.",
                  STYLES["BodyText"]),
        Paragraph("1.1 Scope", STYLES["Heading2"]),
        Paragraph("This schedule applies to fictional FinServe personal loans.", STYLES["BodyText"]),
        PageBreak(),
    ]
    table = Table([["Personal loan principal (INR)", "Fee (INR, before tax)"], *rows],
                  colWidths=[290, 155], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e4edf1")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#7f8f9a")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
    ]))
    policy = [
        Paragraph("2.1 Processing fees", STYLES["Heading2"]),
        Paragraph("Use the principal amount to select the matching band.", STYLES["BodyText"]),
        Spacer(1, 10),
        table,
    ]
    SimpleDocTemplate(str(ROOT / "synthetic" / name), pagesize=letter, title=title).build(intro + policy)


def scan(filename, title, lines):
    page = Image.new("RGB", (1275, 1650), "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype("arial.ttf", 28)
    draw.multiline_text((95, 105), "\n".join([title, "", "Fictional portfolio document.", "", *lines]),
                        font=font, fill="black", spacing=14)
    page.save(ROOT / "generated" / filename, resolution=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scans-only", action="store_true", help="Generate the ignored OCR fixtures.")
    if not parser.parse_args().scans_only:
        fee_pdf("fee-schedule.pdf", "2.0", "2026-01-01", [
            ("Up to 50,000 inclusive", "499"),
            ("Above 50,000 through 100,000 inclusive", "899"),
            ("Above 100,000 through 300,000 inclusive", "1,499"),
        ])
        fee_pdf("fee-schedule-archive.pdf", "1.0", "2025-01-01", [
            ("Above 50,000 through 100,000 inclusive", "749"),
        ])
    (ROOT / "generated").mkdir(exist_ok=True)
    scan("branch-checklist.pdf", "FinServe Branch Closing Checklist", [
        "10.1 Closing verification", "A second employee initials the closing register.",
    ])
    scan("complaint-note.pdf", "FinServe Complaint Handover", [
        "11.1 End-of-shift handover", "Send unresolved ticket references to the next shift lead.",
    ])
    scan("packet-log.pdf", "FinServe Packet Movement Log", [
        "12.1 Transfer", "Record the time of transfer and the receiving employee role.",
    ])
