from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import engine
from app.models import Department

DEFAULT_DEPARTMENTS = [
    ("Emergency", "EMR"),
    ("Medicine", "MED"),
    ("Surgery", "SUR"),
    ("Cardiology", "CAR"),
    ("Obstetrics & Gynaecology", "OBG"),
    ("Paediatrics", "PED"),
    ("Orthopaedics", "ORT"),
    ("ICU", "ICU"),
]


def create_database_schema() -> None:
    Base.metadata.create_all(bind=engine)


def ensure_initial_data(db: Session) -> None:
    for name, code in DEFAULT_DEPARTMENTS:
        exists = db.query(Department).filter(Department.code == code).one_or_none()
        if not exists:
            db.add(Department(name=name, code=code))
    db.commit()
