import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .database import Base, apply_runtime_schema_fixes, engine
from .routers import (
    members,
    loan_types,
    loans,
    auth,
    settings,
    loan_applications,
    loan_repayments,
    loan_fees,
    admin_users,
    offices,
    roles,
    audit,
    payroll_deductions,
    contribution_changes,
    branding,
    notifications,
    cashbook,
    dividends,
    dashboard,
    refunds,
)
from . import refund_models  # register refund tables before create_all()

load_dotenv()

app = FastAPI(title="MACT Cooperative Manager API", version="0.1.0")

allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
# The frontend preview deployments need to call the shared production API.
# Restrict the regex to this Vercel project and team domain so unrelated
# Vercel sites cannot gain cross-origin access.
frontend_preview_origin = (
    r"^https://cooperative-manager-boi2-[a-z0-9-]+-gandepuun-"
    r"lanshimas-projects\.vercel\.app$"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=frontend_preview_origin,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Creates missing tables and applies the compatibility migration before any
# route can query the member model on an existing production database.
# Refund tables are applied only by the controlled manual migration runner.
# Keep them out of application-startup create_all() on live deployments.
Base.metadata.create_all(bind=engine, tables=[t for t in Base.metadata.sorted_tables if not t.name.startswith("refund_")])
apply_runtime_schema_fixes()

app.include_router(members.router)
app.include_router(loan_types.router)
app.include_router(loans.router)
app.include_router(auth.router)
app.include_router(settings.router)
app.include_router(loan_applications.router)
app.include_router(loan_repayments.router)
app.include_router(loan_fees.router)
app.include_router(admin_users.router)
app.include_router(offices.router)
app.include_router(roles.router)
app.include_router(audit.router)
app.include_router(payroll_deductions.router)
app.include_router(contribution_changes.router)
app.include_router(branding.router)
app.include_router(notifications.router)
app.include_router(cashbook.router)
app.include_router(dividends.router)
app.include_router(dashboard.router)
app.include_router(refunds.router)


@app.get("/api/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(
                text("SELECT self_photo_upload_used FROM members LIMIT 0")
            )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={"status": "error", "database": "unavailable"},
        ) from exc
    return {"status": "ok", "database": "ok"}
