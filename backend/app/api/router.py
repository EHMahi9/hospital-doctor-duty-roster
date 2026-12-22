from fastapi import APIRouter

from app.api.routes import assistant, analytics, audit, auth, clinic_sessions, doctors, leaves, notifications, public_clinic_sessions, roster, workforce

api_router = APIRouter()
api_router.include_router(workforce.router, prefix="/workforce", tags=["Workforce"])
api_router.include_router(clinic_sessions.router, prefix="/clinic-sessions", tags=["Clinic Sessions"])
api_router.include_router(public_clinic_sessions.router, prefix="/public/clinic-sessions", tags=["Public Clinic Schedule"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(doctors.router, prefix="/doctors", tags=["Doctor Management"])
api_router.include_router(leaves.router, prefix="/leaves", tags=["Leave Management"])
api_router.include_router(roster.router, prefix="/roster", tags=["Roster"])
api_router.include_router(analytics.router, prefix="/analytics", tags=["Analytics"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])
api_router.include_router(audit.router, prefix="/audit", tags=["Audit Logs"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["Roster Assistant"])
