from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment
from app.services.analytics_service import calculate_monthly_summary, month_bounds


def roster_rows(db: Session, month: int, year: int) -> list[list[str]]:
    start, end = month_bounds(month, year)
    assignments = (
        db.query(DutyAssignment)
        .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
        .filter(DutyAssignment.duty_date >= start, DutyAssignment.duty_date <= end)
        .order_by(DutyAssignment.duty_date.asc(), DutyAssignment.duty_type.asc())
        .all()
    )
    return [
        [
            item.duty_date.isoformat(),
            item.duty_type.value,
            item.shift.value.title(),
            item.doctor.name,
            item.doctor.department.name if item.doctor.department else "",
            item.doctor.designation,
            "Manual" if item.is_manual_override else "Auto",
        ]
        for item in assignments
    ]


def export_roster_xlsx(
    db: Session,
    month: int,
    year: int,
    *,
    clinic_name: str | None = None,
    clinic_address: str | None = None,
) -> BytesIO:
    resolved_clinic = clinic_name or settings.clinic_name
    resolved_address = clinic_address or settings.clinic_address
    wb = Workbook()
    ws = wb.active
    ws.title = f"Roster {year}-{month:02d}"

    ws.append([resolved_clinic])
    ws.append([f"{resolved_address} — Doctor Duty Roster ({date(year, month, 1):%B %Y})"])
    ws.append([])
    ws["A1"].font = Font(bold=True, size=14, color="0F172A")
    ws["A2"].font = Font(size=10, color="475569")

    ws.append(["Date", "Duty Type", "Shift", "Doctor", "Department", "Designation", "Source"])
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    for cell in ws[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for row in roster_rows(db, month, year):
        ws.append(row)

    widths = [14, 24, 14, 26, 22, 24, 12]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + index)].width = width

    summary = calculate_monthly_summary(db, month, year)
    summary_sheet = wb.create_sheet(title="Fairness Summary")
    summary_sheet.append(["Doctor", "Department", "Emergency", "Indoor", "Outdoor", "Night", "Total", "Max Cap", "Fairness"])
    for cell in summary_sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    for row in summary.get("by_doctor", []):
        summary_sheet.append(
            [
                row.get("doctor_name", ""),
                row.get("department", ""),
                row.get("emergency", 0),
                row.get("indoor", 0),
                row.get("outdoor", 0),
                row.get("night", 0),
                row.get("total", 0),
                row.get("max_monthly_duty", 0),
                row.get("fairness_score", 0),
            ]
        )

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream


def export_roster_pdf(
    db: Session,
    month: int,
    year: int,
    *,
    clinic_name: str | None = None,
    clinic_address: str | None = None,
    clinic_phone: str | None = None,
) -> BytesIO:
    resolved_clinic = clinic_name or settings.clinic_name
    resolved_address = clinic_address or settings.clinic_address
    resolved_phone = clinic_phone if clinic_phone is not None else settings.clinic_phone

    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=landscape(A4), rightMargin=24, leftMargin=24, topMargin=22, bottomMargin=22)
    styles = getSampleStyleSheet()
    contact_line = f"{resolved_address}" + (f" · Tel: {resolved_phone}" if resolved_phone else "")
    story = [
        Paragraph(resolved_clinic, styles["Title"]),
        Paragraph(
            f"<b>Doctor Duty Roster — {date(year, month, 1):%B %Y}</b> · {contact_line}",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]

    summary = calculate_monthly_summary(db, month, year)
    by_doctor = summary.get("by_doctor", [])
    if by_doctor:
        story.append(Paragraph("<b>Doctor Workload & Fairness Summary</b>", styles["Heading3"]))
        summary_rows = [["Doctor", "Department", "Emergency", "Indoor", "Outdoor", "Night", "Total", "Fairness"]]
        for item in by_doctor:
            summary_rows.append(
                [
                    str(item.get("doctor_name", "")),
                    str(item.get("department", "") or "-"),
                    str(item.get("emergency", 0)),
                    str(item.get("indoor", 0)),
                    str(item.get("outdoor", 0)),
                    str(item.get("night", 0)),
                    str(item.get("total", 0)),
                    str(item.get("fairness_score", 0)),
                ]
            )
        summary_table = Table(summary_rows, repeatRows=1)
        summary_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0FDFA")]),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (2, 1), (-1, -1), "CENTER"),
                ]
            )
        )
        story.extend([summary_table, Spacer(1, 14)])

    story.append(Paragraph("<b>Daily Duty Schedule</b>", styles["Heading3"]))
    table_data = [["Date", "Duty Type", "Shift", "Doctor", "Department", "Designation", "Source"], *roster_rows(db, month, year)]
    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(table)
    document.build(story)
    stream.seek(0)
    return stream


def format_whatsapp_digest(
    db: Session,
    target_date: date,
    *,
    lang: str = "bn",
    clinic_name: str | None = None,
) -> dict[str, Any]:
    resolved_clinic = clinic_name or settings.clinic_name
    assignments = (
        db.query(DutyAssignment)
        .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
        .filter(DutyAssignment.duty_date == target_date)
        .order_by(DutyAssignment.duty_type.asc())
        .all()
    )

    if lang == "bn":
        header = f"🏥 *{resolved_clinic}*\n📅 তারিখ: {target_date:%d %B, %Y} ({target_date:%A})\n"
        if not assignments:
            body = "এই তারিখে কোনো ডিউটি অ্যাসাইন করা হয়নি।"
        else:
            lines = []
            for item in assignments:
                dept = item.doctor.department.name if item.doctor.department else "General"
                phone = f" ({item.doctor.phone})" if item.doctor.phone else ""
                lines.append(f"• *{item.duty_type.value}*: {item.doctor.name} [{dept}]{phone}")
            body = "\n".join(lines) + "\n\n✅ কনফ্লিক্ট-ফ্রি অটো রোস্টার"
    else:
        header = f"*{resolved_clinic}*\nDate: {target_date:%d %b %Y} ({target_date:%A})\n"
        if not assignments:
            body = "No duty assignments scheduled for this date."
        else:
            lines = []
            for item in assignments:
                dept = item.doctor.department.name if item.doctor.department else "General"
                phone = f" ({item.doctor.phone})" if item.doctor.phone else ""
                lines.append(f"- *{item.duty_type.value}*: {item.doctor.name} [{dept}]{phone}")
            body = "\n".join(lines)

    return {
        "target_date": target_date.isoformat(),
        "clinic_name": resolved_clinic,
        "lang": lang,
        "assignment_count": len(assignments),
        "message": f"{header}\n{body}".strip(),
    }
