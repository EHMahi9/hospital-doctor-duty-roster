from datetime import date
from pathlib import Path

from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import get_password_hash
from app.db.base import Base
from app.models.department import Department
from app.models.doctor import Doctor
from app.models.enums import DutyType, LeaveStatus, LeaveType, PreferredShift, UserRole
from app.models.leave import LeaveRequest
from app.models.user import User
from app.services.export_service import export_roster_pdf, export_roster_xlsx, format_whatsapp_digest
from app.services.roster_scheduler import RosterScheduler
from scripts.provision_clinic_demo import build_shadow_demo


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    TestingSession = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


def _seed_hospital(db):
    dept = Department(name="Emergency", code="EMR")
    admin = User(
        email="admin@b2b.local",
        full_name="Clinic Admin",
        hashed_password=get_password_hash("Admin@123"),
        role=UserRole.ADMIN,
    )
    db.add_all([dept, admin])
    db.flush()
    doctors = []
    for index in range(1, 13):
        user = User(
            email=f"doc{index}@b2b.local",
            full_name=f"Dr. Test {index}",
            hashed_password=get_password_hash("Doctor@123"),
            role=UserRole.DOCTOR,
        )
        db.add(user)
        db.flush()
        doctor = Doctor(
            user_id=user.id,
            name=f"Dr. Test {index}",
            email=user.email,
            phone=f"+880171100{index:04d}",
            department_id=dept.id,
            designation="Medical Officer",
            max_monthly_duty=20,
            preferred_shift=PreferredShift.FLEXIBLE,
            weekly_off_day="Friday",
        )
        db.add(doctor)
        doctors.append(doctor)
    db.commit()
    return admin, doctors


def test_suggest_replacements_excludes_conflicted_doctors(db_session):
    admin, doctors = _seed_hospital(db_session)
    scheduler = RosterScheduler(db_session)
    scheduler.generate_monthly_roster(month=12, year=2026, actor=admin, overwrite=True, seed=42)

    target_date = date(2026, 12, 8)  # Tuesday
    on_leave_doc = doctors[0]
    db_session.add(
        LeaveRequest(
            doctor_id=on_leave_doc.id,
            leave_date=target_date,
            leave_type=LeaveType.SICK,
            reason="Sick leave",
            status=LeaveStatus.APPROVED,
        )
    )
    db_session.commit()

    candidates = scheduler.suggest_replacements(
        duty_date=target_date,
        duty_type=DutyType.EMERGENCY_MORNING,
        exclude_doctor_id=doctors[1].id,
        limit=5,
    )
    candidate_ids = {item["doctor_id"] for item in candidates}
    assert on_leave_doc.id not in candidate_ids
    assert doctors[1].id not in candidate_ids
    # Candidates must be sorted by suitability_score ascending
    scores = [item["suitability_score"] for item in candidates]
    assert scores == sorted(scores)


def test_branded_exports_and_whatsapp_digest(db_session):
    admin, _ = _seed_hospital(db_session)
    RosterScheduler(db_session).generate_monthly_roster(month=12, year=2026, actor=admin, overwrite=True, seed=42)

    pdf_bytes = export_roster_pdf(
        db_session,
        12,
        2026,
        clinic_name="Alpha Diagnostic Clinic",
        clinic_address="Savar, Dhaka",
        clinic_phone="+8801700000000",
    ).getvalue()
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500

    xlsx_stream = export_roster_xlsx(
        db_session,
        12,
        2026,
        clinic_name="Alpha Diagnostic Clinic",
        clinic_address="Savar, Dhaka",
    )
    wb = load_workbook(xlsx_stream)
    assert wb.sheetnames == ["Roster 2026-12", "Fairness Summary"]
    assert wb["Roster 2026-12"]["A1"].value == "Alpha Diagnostic Clinic"
    assert wb["Fairness Summary"].max_row >= 2

    digest_bn = format_whatsapp_digest(db_session, date(2026, 12, 1), lang="bn", clinic_name="Alpha Diagnostic Clinic")
    assert "Alpha Diagnostic Clinic" in digest_bn["message"]
    assert digest_bn["assignment_count"] > 0


def test_shadow_demo_generator_creates_pdf_and_pitch(tmp_path: Path):
    clinic_config = {
        "clinic_name": "Metro Care Clinic",
        "clinic_address": "Uttara, Dhaka",
        "clinic_phone": "+880 1800-000111",
        "doctors": [
            {"name": f"Dr. Demo {i}", "department_code": "EMR", "max_monthly_duty": 20}
            for i in range(1, 13)
        ],
    }
    result = build_shadow_demo(
        clinic_config=clinic_config,
        month=12,
        year=2026,
        out_dir=tmp_path,
    )
    pdf_file = Path(result["pdf_path"])
    pitch_file = Path(result["pitch_path"])
    assert pdf_file.exists() and pdf_file.read_bytes().startswith(b"%PDF")
    assert pitch_file.exists()
    pitch_text = pitch_file.read_text(encoding="utf-8")
    assert "Metro Care Clinic" in pitch_text
    assert int(result["assignments_created"]) > 0
