"""API routes for Hospital Assets, Maintenance Work Orders, Vendors, Procurement, and Contracts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.supply_assets_service import SupplyAssetsService

router = APIRouter(prefix="/assets-procurement", tags=["assets-maintenance-vendors-procurement-contracts"])


class AssetCreate(BaseModel):
    asset_tag: str = Field(min_length=2, max_length=48)
    asset_name: str = Field(min_length=2, max_length=180)
    asset_category: Literal["biomedical", "facility", "it_infra", "surgical"]
    branch_id: str
    serial_number: str = Field(min_length=2, max_length=100)
    purchase_cost: float = Field(ge=0)
    warranty_expires_on: date | None = None


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    asset_tag: str
    asset_name: str
    asset_category: str
    branch_id: str
    condition_status: str
    purchase_cost: float


class WorkOrderCreate(BaseModel):
    asset_id: str
    work_type: Literal["preventive", "corrective", "calibration"] = "preventive"
    priority: Literal["routine", "urgent", "critical"] = "routine"
    technician_name: str | None = None


class WorkOrderComplete(BaseModel):
    downtime_hours: float = Field(ge=0.0, le=720.0)
    calibration_passed: bool | None = None


class WorkOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    work_order_number: str
    asset_id: str
    work_type: str
    status: str
    calibration_passed: bool | None
    downtime_hours: float


class VendorCreate(BaseModel):
    vendor_code: str = Field(min_length=2, max_length=40)
    legal_name: str = Field(min_length=2, max_length=180)
    category: Literal["pharma", "biomedical", "consumables", "facilities"]
    tax_registration: str = Field(min_length=4, max_length=64)
    is_approved_vendor: bool = True
    quality_rating: int = Field(default=4, ge=1, le=5)


class VendorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    vendor_code: str
    legal_name: str
    category: str
    is_approved_vendor: bool
    quality_rating: int


class ProcurementCreate(BaseModel):
    vendor_id: str
    branch_id: str
    item_summary: str = Field(min_length=3)
    total_amount: float = Field(gt=0)


class ProcurementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    po_number: str
    vendor_id: str
    total_amount: float
    approval_status: str
    approved_at: datetime | None


class ContractCreate(BaseModel):
    contract_code: str = Field(min_length=2, max_length=40)
    vendor_id: str
    contract_type: Literal["amc", "supply", "payer", "outsourcing"] = "amc"
    start_date: date
    end_date: date
    annual_value: float = Field(gt=0)
    auto_renew: bool = False


class ContractResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    contract_code: str
    vendor_id: str
    contract_type: str
    start_date: date
    end_date: date
    annual_value: float
    status: str


@router.post("/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED)
def register_hospital_asset(
    payload: AssetCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> AssetResponse:
    asset = SupplyAssetsService(db).register_asset(principal, **payload.model_dump())
    return AssetResponse.model_validate(asset)


@router.get("/assets", response_model=list[AssetResponse])
def list_hospital_assets(
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> list[AssetResponse]:
    return [AssetResponse.model_validate(a) for a in SupplyAssetsService(db).list_assets(principal.organization_id)]


@router.post("/work-orders", response_model=WorkOrderResponse, status_code=status.HTTP_201_CREATED)
def create_maintenance_work_order(
    payload: WorkOrderCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> WorkOrderResponse:
    wo = SupplyAssetsService(db).create_work_order(principal, **payload.model_dump())
    return WorkOrderResponse.model_validate(wo)


@router.post("/work-orders/{work_order_id}/complete", response_model=WorkOrderResponse)
def complete_maintenance_work_order(
    work_order_id: str,
    payload: WorkOrderComplete,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> WorkOrderResponse:
    wo = SupplyAssetsService(db).complete_work_order(principal, work_order_id, **payload.model_dump())
    return WorkOrderResponse.model_validate(wo)


@router.post("/vendors", response_model=VendorResponse, status_code=status.HTTP_201_CREATED)
def register_healthcare_vendor(
    payload: VendorCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> VendorResponse:
    vendor = SupplyAssetsService(db).register_vendor(principal, **payload.model_dump())
    return VendorResponse.model_validate(vendor)


@router.post("/procurement", response_model=ProcurementResponse, status_code=status.HTTP_201_CREATED)
def create_procurement_order(
    payload: ProcurementCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> ProcurementResponse:
    po = SupplyAssetsService(db).create_purchase_order(principal, **payload.model_dump())
    return ProcurementResponse.model_validate(po)


@router.post("/procurement/{po_id}/transition", response_model=ProcurementResponse)
def transition_procurement_order(
    po_id: str,
    target_status: Literal["approved", "received", "rejected"],
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> ProcurementResponse:
    po = SupplyAssetsService(db).approve_or_receive_po(principal, po_id, target_status=target_status)
    return ProcurementResponse.model_validate(po)


@router.post("/contracts", response_model=ContractResponse, status_code=status.HTTP_201_CREATED)
def create_hospital_contract(
    payload: ContractCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> ContractResponse:
    contract = SupplyAssetsService(db).create_contract(principal, **payload.model_dump())
    return ContractResponse.model_validate(contract)


@router.get("/contracts/expiring", response_model=list[ContractResponse])
def list_expiring_contracts(
    within_days: int = Query(default=30, ge=1, le=365),
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> list[ContractResponse]:
    contracts = SupplyAssetsService(db).list_expiring_contracts(principal.organization_id, within_days=within_days)
    return [ContractResponse.model_validate(c) for c in contracts]


@router.get("/summary")
def get_assets_and_supply_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> dict:
    return SupplyAssetsService(db).get_supply_and_asset_summary(principal.organization_id)
