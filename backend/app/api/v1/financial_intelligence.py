"""API routes for Hospital Financial Intelligence, AR Aging, Budgets, Forecasting, and CSV Ledger Export."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.financial_intelligence_service import FinancialIntelligenceService

router = APIRouter(prefix="/finance-intel", tags=["financial-intelligence"])


class BudgetCreate(BaseModel):
    fiscal_period: str = Field(min_length=4, max_length=24)
    department_id: str
    allocated_amount: float = Field(gt=0)
    alert_threshold_pct: float = Field(default=85.0, ge=10.0, le=100.0)
    notes: str | None = None


class BudgetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    fiscal_period: str
    department_id: str
    allocated_amount: float
    alert_threshold_pct: float


class ExpenseCreate(BaseModel):
    category: Literal["staffing", "pharmacy", "maintenance", "utilities", "consumables", "equipment"]
    department_id: str
    branch_id: str
    amount: float = Field(gt=0)
    incurred_on: date
    vendor_reference: str | None = None
    description: str | None = None


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    expense_number: str
    category: str
    department_id: str
    amount: float
    incurred_on: date


@router.get("/revenue-cycle")
def get_revenue_cycle_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> dict:
    return FinancialIntelligenceService(db).get_revenue_cycle_summary(principal.organization_id)


@router.post("/budgets", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_department_budget(
    payload: BudgetCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> BudgetResponse:
    budget = FinancialIntelligenceService(db).create_budget(principal, **payload.model_dump())
    return BudgetResponse.model_validate(budget)


@router.get("/budgets/variance")
def get_budget_variance(
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    return FinancialIntelligenceService(db).get_budget_variance(principal.organization_id)


@router.get("/alerts")
def get_financial_alerts(
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> dict:
    return FinancialIntelligenceService(db).get_expense_and_budget_alerts(principal.organization_id)


@router.post("/expenses", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def record_hospital_expense(
    payload: ExpenseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:write")),
    db: Session = Depends(get_db),
) -> ExpenseResponse:
    exp = FinancialIntelligenceService(db).record_expense(principal, **payload.model_dump())
    return ExpenseResponse.model_validate(exp)


@router.get("/export/csv")
def export_financial_ledger_csv(
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> Response:
    csv_body = FinancialIntelligenceService(db).export_financial_ledger_csv(principal.organization_id)
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=careconnect_financial_ledger.csv"},
    )
