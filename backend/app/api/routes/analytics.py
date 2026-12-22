from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.analytics import BalanceLedgerRead, DashboardOverview
from app.services.analytics_service import calculate_monthly_summary, dashboard_overview

router = APIRouter()


@router.get("/overview", response_model=DashboardOverview)
def overview(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    today = date.today()
    return dashboard_overview(db, month or today.month, year or today.year)


@router.get("/balance-ledger", response_model=list[BalanceLedgerRead])
def balance_ledger(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    today = date.today()
    resolved_month = month or today.month
    resolved_year = year or today.year
    summary = calculate_monthly_summary(db, resolved_month, resolved_year)
    return [
        {
            "doctor_id": row["doctor_id"],
            "doctor_name": row["doctor_name"],
            "month": resolved_month,
            "year": resolved_year,
            "emergency_count": row["emergency"],
            "indoor_count": row["indoor"],
            "outdoor_count": row["outdoor"],
            "night_count": row["night"],
            "total_duties": row["total"],
            "extra_duties": row["excess_duties"],
            "missed_duties": 0,
            "overtime_hours": row["overtime_hours"],
            "fairness_score": row["fairness_score"],
            "workload_score": row["weighted_workload"],
        }
        for row in summary["by_doctor"]
    ]
