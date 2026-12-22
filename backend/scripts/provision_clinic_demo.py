from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
import tempfile

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))

from app.core.security import get_password_hash
import secrets
from app.db.base import Base
from app.db.init_db import ensure_initial_data
from app.models.department import Department
from app.models.doctor import Doctor
from app.models.enums import PreferredShift, UserRole
from app.models.user import User
from app.services.export_service import export_roster_pdf, format_whatsapp_digest
from app.services.roster_scheduler import RosterScheduler


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "clinic-demo"


def build_shadow_demo(
    *,
    clinic_config: dict,
    month: int,
    year: int,
    out_dir: Path,
) -> dict[str, str]:
    clinic_name = clinic_config["clinic_name"]
    clinic_address = clinic_config.get("clinic_address", "Dhaka, Bangladesh")
    clinic_phone = clinic_config.get("clinic_phone", "")
    doctors_input = clinic_config.get("doctors", [])
    if not doctors_input:
        raise ValueError("Clinic config JSON must include at least one doctor entry.")

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(clinic_name)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "shadow_demo.db"
        engine = create_engine(f"sqlite:///{db_path}")
        SessionLocal = sessionmaker(bind=engine)
        Base.metadata.create_all(bind=engine)

        db = SessionLocal()
        try:
            ensure_initial_data(db)
            admin = User(
                email="demo-admin@clinic.local",
                full_name="Clinic Coordinator",
                hashed_password=get_password_hash(secrets.token_urlsafe(24)),
                role=UserRole.ADMIN,
                is_active=True,
            )
            db.add(admin)
            db.flush()

            dept_map = {dept.code: dept for dept in db.query(Department).all()}
            for idx, doc in enumerate(doctors_input, start=1):
                code = doc.get("department_code", "EMR").upper()
                if code not in dept_map:
                    new_dept = Department(name=doc.get("department_name", code), code=code)
                    db.add(new_dept)
                    db.flush()
                    dept_map[code] = new_dept

                email = doc.get("email") or f"doc{idx}@{slug}.local"
                user = User(
                    email=email,
                    full_name=doc["name"],
                    hashed_password=get_password_hash(secrets.token_urlsafe(24)),
                    role=UserRole.DOCTOR,
                    is_active=True,
                )
                db.add(user)
                db.flush()

                preferred = PreferredShift(doc.get("preferred_shift", "flexible"))
                db.add(
                    Doctor(
                        user_id=user.id,
                        name=doc["name"],
                        email=email,
                        phone=doc.get("phone", "+8801700000000"),
                        department_id=dept_map[code].id,
                        designation=doc.get("designation", "Medical Officer"),
                        max_monthly_duty=int(doc.get("max_monthly_duty", 16)),
                        preferred_shift=preferred,
                        weekly_off_day=doc.get("weekly_off_day", "Friday"),
                        is_active=True,
                    )
                )

            db.commit()
            scheduler = RosterScheduler(db)
            result = scheduler.generate_monthly_roster(
                month=month,
                year=year,
                actor=admin,
                overwrite=True,
                seed=int(f"{year}{month:02d}"),
            )

            pdf_stream = export_roster_pdf(
                db,
                month,
                year,
                clinic_name=clinic_name,
                clinic_address=clinic_address,
                clinic_phone=clinic_phone,
            )
            pdf_path = out_dir / f"{slug}-roster-{year}-{month:02d}.pdf"
            pdf_path.write_bytes(pdf_stream.getvalue())

            sample_day = date(year, month, 1)
            digest_bn = format_whatsapp_digest(db, sample_day, lang="bn", clinic_name=clinic_name)

            pitch_path = out_dir / f"{slug}-pitch.txt"
            pitch_text = (
                f"=== SHADOW-DEMO PITCH FOR: {clinic_name} ===\n"
                f"Generated Roster: {result['assignments_created']} assignments | Conflicts: {len(result['conflicts'])}\n"
                f"Attached PDF: {pdf_path}\n\n"
                f"--- BANGLA WHATSAPP / IN-PERSON PITCH ---\n"
                f"আসসালামু আলাইকুম স্যার,\n"
                f"আমি ইবনুল হাসান মাহি (সফটওয়্যার ইঞ্জিনিয়ার)। আপনাদের *{clinic_name}*-এর জন্য আগামী "
                f"{date(year, month, 1):%B %Y} মাসের সম্পূর্ণ কনফ্লিক্ট-ফ্রি ডাক্তার ডিউটি রোস্টারের একটি লাইভ "
                f"স্যাম্পল PDF তৈরি করে পাঠালাম।\n\n"
                f"এই সিস্টেমে যা থাকছে:\n"
                f"১. {len(doctors_input)} জন ডাক্তারের ন্যায্য শিফট বণ্টন (কারো পরপর ২ রাত ডিউটি বা ছুটির দিনে ডিউটি পড়বে না)\n"
                f"২. ১ ক্লিকে ব্র্যান্ডেড PDF/Excel প্রিন্ট ও ডক্টর ফেয়ারনেস রিপোর্ট\n"
                f"৩. জরুরি ছুটিতে ১ ক্লিকে বিকল্প ডাক্তার (Find Cover) ও WhatsApp শিফট সামারি\n\n"
                f"--- SAMPLE DAILY WHATSAPP BROADCAST ({sample_day.isoformat()}) ---\n"
                f"{digest_bn['message']}\n"
            )
            pitch_path.write_text(pitch_text, encoding="utf-8")

            return {
                "pdf_path": str(pdf_path),
                "pitch_path": str(pitch_path),
                "assignments_created": str(result["assignments_created"]),
                "conflict_count": str(len(result["conflicts"])),
            }
        finally:
            db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a branded clinic shadow-demo PDF & WhatsApp pitch.")
    parser.add_argument("--clinic-json", required=True, type=Path, help="Path to target clinic JSON config.")
    next_month = date.today().replace(day=28) + timedelta(days=4)
    parser.add_argument("--month", type=int, default=next_month.month)
    parser.add_argument("--year", type=int, default=next_month.year)
    parser.add_argument("--out-dir", type=Path, default=ROOT.parent / "demos")
    args = parser.parse_args()

    config = json.loads(args.clinic_json.read_text(encoding="utf-8"))
    summary = build_shadow_demo(
        clinic_config=config,
        month=args.month,
        year=args.year,
        out_dir=args.out_dir,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
