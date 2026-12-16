"""Business service for Hospital Assets, Maintenance Work Orders, Vendors, Procurement, and Contracts."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.organization import Branch
from backend.app.models.supply_assets import (
    HealthcareVendor,
    HospitalAsset,
    HospitalContract,
    MaintenanceWorkOrder,
    ProcurementOrder,
)
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class SupplyAssetsService:
    """Manages hospital physical assets, biomedical maintenance, vendor vetting, procurement, and contracts."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.asset_repo = TenantScopedRepository(HospitalAsset, session)
        self.wo_repo = TenantScopedRepository(MaintenanceWorkOrder, session)
        self.vendor_repo = TenantScopedRepository(HealthcareVendor, session)
        self.po_repo = TenantScopedRepository(ProcurementOrder, session)
        self.contract_repo = TenantScopedRepository(HospitalContract, session)
        self.branch_repo = TenantScopedRepository(Branch, session)
        self.audit = AuditService(session)

    def register_asset(
        self,
        principal: AuthenticatedPrincipal,
        *,
        asset_tag: str,
        asset_name: str,
        asset_category: str,
        branch_id: str,
        serial_number: str,
        purchase_cost: float,
        warranty_expires_on: date | None,
    ) -> HospitalAsset:
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        asset = HospitalAsset(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            asset_tag=asset_tag,
            asset_name=asset_name,
            asset_category=asset_category,
            branch_id=branch.id,
            serial_number=serial_number,
            purchase_cost=purchase_cost,
            warranty_expires_on=warranty_expires_on,
        )
        return self.asset_repo.create(asset)

    def list_assets(self, organization_id: str) -> list[HospitalAsset]:
        return list(
            self.session.scalars(
                select(HospitalAsset).where(HospitalAsset.organization_id == organization_id).order_by(HospitalAsset.asset_tag)
            ).all()
        )

    def create_work_order(
        self,
        principal: AuthenticatedPrincipal,
        *,
        asset_id: str,
        work_type: str,
        priority: str,
        technician_name: str | None,
    ) -> MaintenanceWorkOrder:
        asset = self.asset_repo.get_by_id(asset_id, principal.organization_id)
        if work_type == "corrective" and priority == "critical":
            asset.condition_status = "maintenance_required"
        wo = MaintenanceWorkOrder(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            work_order_number=f"WO-{uuid.uuid4().hex[:8].upper()}",
            asset_id=asset.id,
            work_type=work_type,
            priority=priority,
            technician_name=technician_name,
        )
        return self.wo_repo.create(wo)

    def complete_work_order(
        self,
        principal: AuthenticatedPrincipal,
        work_order_id: str,
        *,
        downtime_hours: float,
        calibration_passed: bool | None,
    ) -> MaintenanceWorkOrder:
        wo = self.wo_repo.get_by_id(work_order_id, principal.organization_id)
        asset = self.asset_repo.get_by_id(wo.asset_id, principal.organization_id)
        wo.downtime_hours = downtime_hours
        wo.calibration_passed = calibration_passed
        wo.status = "completed"
        wo.completed_at = datetime.now(timezone.utc)
        if calibration_passed is False:
            asset.condition_status = "out_of_service"
        else:
            asset.condition_status = "operational"
        self.session.flush()
        return wo

    def register_vendor(
        self,
        principal: AuthenticatedPrincipal,
        *,
        vendor_code: str,
        legal_name: str,
        category: str,
        tax_registration: str,
        is_approved_vendor: bool,
        quality_rating: int,
    ) -> HealthcareVendor:
        vendor = HealthcareVendor(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            vendor_code=vendor_code,
            legal_name=legal_name,
            category=category,
            tax_registration=tax_registration,
            is_approved_vendor=is_approved_vendor,
            quality_rating=quality_rating,
        )
        return self.vendor_repo.create(vendor)

    def create_purchase_order(
        self,
        principal: AuthenticatedPrincipal,
        *,
        vendor_id: str,
        branch_id: str,
        item_summary: str,
        total_amount: float,
    ) -> ProcurementOrder:
        vendor = self.vendor_repo.get_by_id(vendor_id, principal.organization_id)
        if not vendor.is_approved_vendor:
            raise ClinicalSafetyError("Cannot raise procurement order for an unapproved healthcare vendor.")
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        po = ProcurementOrder(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            po_number=f"PO-{uuid.uuid4().hex[:8].upper()}",
            vendor_id=vendor.id,
            branch_id=branch.id,
            item_summary=item_summary,
            total_amount=total_amount,
            approval_status="submitted",
        )
        return self.po_repo.create(po)

    def approve_or_receive_po(
        self,
        principal: AuthenticatedPrincipal,
        po_id: str,
        *,
        target_status: str,
    ) -> ProcurementOrder:
        po = self.po_repo.get_by_id(po_id, principal.organization_id)
        if target_status == "received" and po.approval_status != "approved":
            raise ValidationConflictError("Purchase order must be approved before marking goods received.")
        if target_status == "approved":
            po.approved_by_id = principal.user_id
            po.approved_at = datetime.now(timezone.utc)
        po.approval_status = target_status
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action=f"PROCUREMENT_PO_{target_status.upper()}",
            resource_type="ProcurementOrder",
            resource_id=po.id,
            details={"po_number": po.po_number, "total_amount": po.total_amount},
        )
        return po

    def create_contract(
        self,
        principal: AuthenticatedPrincipal,
        *,
        contract_code: str,
        vendor_id: str,
        contract_type: str,
        start_date: date,
        end_date: date,
        annual_value: float,
        auto_renew: bool,
    ) -> HospitalContract:
        if end_date <= start_date:
            raise ValidationConflictError("Contract end_date must be after start_date.")
        vendor = self.vendor_repo.get_by_id(vendor_id, principal.organization_id)
        contract = HospitalContract(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            contract_code=contract_code,
            vendor_id=vendor.id,
            contract_type=contract_type,
            start_date=start_date,
            end_date=end_date,
            annual_value=annual_value,
            auto_renew=auto_renew,
        )
        return self.contract_repo.create(contract)

    def list_expiring_contracts(self, organization_id: str, *, within_days: int = 30) -> list[HospitalContract]:
        cutoff = date.today() + timedelta(days=within_days)
        return list(
            self.session.scalars(
                select(HospitalContract)
                .where(
                    HospitalContract.organization_id == organization_id,
                    HospitalContract.status == "active",
                    HospitalContract.end_date <= cutoff,
                )
                .order_by(HospitalContract.end_date.asc())
            ).all()
        )

    def get_supply_and_asset_summary(self, organization_id: str) -> dict:
        assets = self.list_assets(organization_id)
        work_orders = list(
            self.session.scalars(
                select(MaintenanceWorkOrder).where(MaintenanceWorkOrder.organization_id == organization_id)
            ).all()
        )
        pos = list(
            self.session.scalars(
                select(ProcurementOrder).where(ProcurementOrder.organization_id == organization_id)
            ).all()
        )
        completed_wos = [w for w in work_orders if w.status == "completed"]
        passed_cal = sum(1 for w in completed_wos if w.calibration_passed is True)
        return {
            "total_assets": len(assets),
            "operational_assets": sum(1 for a in assets if a.condition_status == "operational"),
            "out_of_service_assets": sum(1 for a in assets if a.condition_status == "out_of_service"),
            "total_work_orders": len(work_orders),
            "calibration_pass_rate_pct": (
                round((passed_cal / len(completed_wos)) * 100.0, 2) if completed_wos else 0.0
            ),
            "total_downtime_hours": round(sum(float(w.downtime_hours) for w in completed_wos), 2),
            "total_procurement_orders": len(pos),
            "approved_or_received_spend": round(
                sum(float(p.total_amount) for p in pos if p.approval_status in {"approved", "received"}),
                2,
            ),
        }
