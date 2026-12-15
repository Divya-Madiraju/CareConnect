"""Laboratory LIMS and Pharmacy inventory/dispensing services."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.lab_pharmacy import (
    LabOrder,
    LabResult,
    LabSample,
    LabTestCatalog,
    MedicineBatch,
    MedicineInventoryItem,
    PharmacyDispenseRecord,
)
from backend.app.models.patient import Patient
from backend.app.models.prescription import Prescription
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.lab_pharmacy import (
    LabOrderCreate,
    LabResultEntryCreate,
    LabSampleCreate,
    LabTestCreate,
    MedicineBatchCreate,
    MedicineCreate,
    PharmacyDispenseCreate,
)
from backend.app.services.audit_service import AuditService


class LabService:
    """LIMS order -> sample collection -> draft result -> verification -> release workflow."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.catalog_repo = TenantScopedRepository(LabTestCatalog, session)
        self.order_repo = TenantScopedRepository(LabOrder, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def add_test(self, principal: AuthenticatedPrincipal, payload: LabTestCreate) -> LabTestCatalog:
        return self.catalog_repo.create(LabTestCatalog(organization_id=principal.organization_id, **payload.model_dump()))

    def create_order(self, principal: AuthenticatedPrincipal, payload: LabOrderCreate) -> LabOrder:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        test = self.catalog_repo.get_by_id(payload.test_id, principal.organization_id)
        order = LabOrder(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            order_number=f"LAB-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            test_id=test.id,
            ordered_by_user_id=principal.user_id,
            encounter_id=payload.encounter_id,
            priority=payload.priority,
            status="ordered",
            clinical_notes=payload.clinical_notes,
        )
        return self.order_repo.create(order)

    def collect_sample(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: LabSampleCreate,
    ) -> LabSample:
        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        sample = LabSample(
            organization_id=principal.organization_id,
            lab_order_id=order.id,
            sample_barcode=payload.sample_barcode or f"SMP-{uuid.uuid4().hex[:8].upper()}",
            specimen_type=payload.specimen_type,
            collected_by_user_id=principal.user_id,
            collected_at=datetime.now(timezone.utc),
            processing_status="collected",
        )
        order.status = "sample_collected"
        self.session.add(sample)
        self.session.flush()
        self.session.refresh(sample)
        return sample

    def enter_draft_result(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: LabResultEntryCreate,
    ) -> LabResult:
        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        test = self.catalog_repo.get_by_id(order.test_id, principal.organization_id)

        is_abnormal = False
        is_critical = False
        if payload.value_numeric is not None:
            v = payload.value_numeric
            if (test.ref_low is not None and v < test.ref_low) or (test.ref_high is not None and v > test.ref_high):
                is_abnormal = True
            if (test.critical_low is not None and v <= test.critical_low) or (
                test.critical_high is not None and v >= test.critical_high
            ):
                is_critical = True
                is_abnormal = True

        result = LabResult(
            organization_id=principal.organization_id,
            lab_order_id=order.id,
            value_numeric=payload.value_numeric,
            value_text=payload.value_text,
            unit=test.unit,
            is_abnormal=is_abnormal,
            is_critical=is_critical,
            critical_escalated=is_critical,
            result_status="draft",
            entered_by_user_id=principal.user_id,
            comments=payload.comments,
        )
        order.status = "draft_result"
        self.session.add(result)
        self.session.flush()
        self.session.refresh(result)

        if is_critical:
            self.audit.record(
                organization_id=principal.organization_id,
                actor_id=principal.user_id,
                actor_role=principal.role,
                action="LAB_CRITICAL_RESULT_ESCALATED",
                resource_type="LabResult",
                resource_id=result.id,
                details={"order_id": order.id, "value": payload.value_text},
            )
        return result

    def verify_and_release(self, principal: AuthenticatedPrincipal, result_id: str, *, release: bool = True) -> LabResult:
        result = TenantScopedRepository(LabResult, self.session).get_by_id(result_id, principal.organization_id)
        now = datetime.now(timezone.utc)
        result.verified_by_user_id = principal.user_id
        result.verified_at = now
        result.result_status = "released" if release else "verified"
        if release:
            result.released_at = now

        order = self.order_repo.get_by_id(result.lab_order_id, principal.organization_id)
        order.status = "released" if release else "verified"
        self.session.flush()
        return result

    def list_released_reports_for_patient(self, organization_id: str, patient_id: str) -> list[LabResult]:
        """Return ONLY verified & released lab results; draft results are excluded from final reports."""
        stmt = (
            select(LabResult)
            .join(LabOrder, LabResult.lab_order_id == LabOrder.id)
            .where(
                LabResult.organization_id == organization_id,
                LabOrder.patient_id == patient_id,
                LabResult.result_status == "released",
            )
        )
        return list(self.session.scalars(stmt).all())


class PharmacyService:
    """Manages medicine catalog, FEFO batch inventory, expiry alerts, and prescription dispensing."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.med_repo = TenantScopedRepository(MedicineInventoryItem, session)
        self.rx_repo = TenantScopedRepository(Prescription, session)
        self.audit = AuditService(session)

    def add_medicine(self, principal: AuthenticatedPrincipal, payload: MedicineCreate) -> MedicineInventoryItem:
        return self.med_repo.create(
            MedicineInventoryItem(
                organization_id=principal.organization_id,
                generic_name=payload.generic_name.lower(),
                **payload.model_dump(exclude={"generic_name"}),
            )
        )

    def add_batch(self, principal: AuthenticatedPrincipal, payload: MedicineBatchCreate) -> MedicineBatch:
        self.med_repo.get_by_id(payload.medicine_id, principal.organization_id)
        batch = MedicineBatch(organization_id=principal.organization_id, **payload.model_dump())
        self.session.add(batch)
        self.session.flush()
        self.session.refresh(batch)
        return batch

    def list_expiring_batches(self, organization_id: str, *, within_days: int = 30) -> list[MedicineBatch]:
        cutoff = date.today() + timedelta(days=within_days)
        return list(
            self.session.scalars(
                select(MedicineBatch).where(
                    MedicineBatch.organization_id == organization_id,
                    MedicineBatch.quantity_available > 0,
                    MedicineBatch.expiry_date <= cutoff,
                )
            ).all()
        )

    def dispense(self, principal: AuthenticatedPrincipal, payload: PharmacyDispenseCreate) -> PharmacyDispenseRecord:
        rx = self.rx_repo.get_by_id(payload.prescription_id, principal.organization_id)
        if rx.status not in {"verified", "transmitted"}:
            raise ClinicalSafetyError("Prescription must be transmitted or pharmacist-verified before dispensing.")

        med = self.med_repo.get_by_id(payload.medicine_id, principal.organization_id)
        today = date.today()
        # FEFO: earliest non-expired batch with stock
        batch = self.session.scalar(
            select(MedicineBatch)
            .where(
                MedicineBatch.organization_id == principal.organization_id,
                MedicineBatch.medicine_id == med.id,
                MedicineBatch.expiry_date >= today,
                MedicineBatch.quantity_available >= payload.quantity,
            )
            .order_by(MedicineBatch.expiry_date.asc())
        )
        if batch is None:
            raise ValidationConflictError("Insufficient unexpired stock available for dispensing.")

        batch.quantity_available -= payload.quantity
        total_amount = round(float(med.unit_price) * payload.quantity, 2)
        dispense = PharmacyDispenseRecord(
            organization_id=principal.organization_id,
            dispense_number=f"DSP-{uuid.uuid4().hex[:8].upper()}",
            prescription_id=rx.id,
            patient_id=rx.patient_id,
            medicine_id=med.id,
            batch_id=batch.id,
            quantity_dispensed=payload.quantity,
            total_amount=total_amount,
            dispensed_by_user_id=principal.user_id,
            dispensed_at=datetime.now(timezone.utc),
        )
        rx.status = "dispensed"
        self.session.add(dispense)
        self.session.flush()
        self.session.refresh(dispense)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PHARMACY_DISPENSED",
            resource_type="PharmacyDispenseRecord",
            resource_id=dispense.id,
            details={"prescription_id": rx.id, "batch_id": batch.id, "qty": payload.quantity},
        )
        return dispense
