"""Laboratory LIMS and Pharmacy inventory/dispensing services."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
import math
import statistics

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import AuthorizationError, ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.lab_pharmacy import (
    LabOrder,
    LabQualityControlRun,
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
    LabQCReviewRequest,
    LabQCRunCreate,
    LabResultEntryCreate,
    LabSampleCreate,
    LabTestCreate,
    MedicineBatchCreate,
    MedicineCreate,
    PharmacyDispenseCreate,
)
from backend.app.services.audit_service import AuditService


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


def evaluate_westgard_rules(current_z: float, previous_z_newest_first: list[float]) -> tuple[str, list[str]]:
    """Evaluate Westgard multi-rule QC criteria across current and sequential prior observations.

    Distinguishes warning rule (`1_2s`) from rejection rules (`1_3s`, `2_2s`, `R_4s`, `4_1s`, `10x`).
    Sequential rules only execute when sufficient observations exist.
    """
    seq = [current_z, *previous_z_newest_first]
    rejections: list[str] = []
    warnings: list[str] = []

    if abs(current_z) > 3.0:
        rejections.append("1_3s")
    elif abs(current_z) > 2.0:
        warnings.append("1_2s")

    if len(seq) >= 2:
        if (seq[0] > 2.0 and seq[1] > 2.0) or (seq[0] < -2.0 and seq[1] < -2.0):
            rejections.append("2_2s")
        if abs(seq[0] - seq[1]) >= 4.0 and (seq[0] * seq[1] < 0):
            rejections.append("R_4s")

    if len(seq) >= 4:
        if all(z > 1.0 for z in seq[:4]) or all(z < -1.0 for z in seq[:4]):
            rejections.append("4_1s")

    if len(seq) >= 10:
        if all(z > 0.0 for z in seq[:10]) or all(z < 0.0 for z in seq[:10]):
            rejections.append("10x")

    if rejections:
        return "rejected", [*rejections, *warnings]
    if warnings:
        return "warning", warnings
    return "accepted", []


class LabService:
    """LIMS order -> sample collection -> draft result -> verification -> release workflow."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.catalog_repo = TenantScopedRepository(LabTestCatalog, session)
        self.order_repo = TenantScopedRepository(LabOrder, session)
        self.sample_repo = TenantScopedRepository(LabSample, session)
        self.qc_repo = TenantScopedRepository(LabQualityControlRun, session)
        self.result_repo = TenantScopedRepository(LabResult, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def add_test(self, principal: AuthenticatedPrincipal, payload: LabTestCreate) -> LabTestCatalog:
        return self.catalog_repo.create(LabTestCatalog(organization_id=principal.organization_id, **payload.model_dump()))

    def list_catalog(self, organization_id: str) -> list[LabTestCatalog]:
        return list(
            self.session.scalars(
                select(LabTestCatalog)
                .where(LabTestCatalog.organization_id == organization_id, LabTestCatalog.is_deleted.is_(False))
                .order_by(LabTestCatalog.test_code)
            ).all()
        )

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
        now = datetime.now(timezone.utc)
        sample = LabSample(
            organization_id=principal.organization_id,
            lab_order_id=order.id,
            sample_barcode=payload.sample_barcode or f"SMP-{uuid.uuid4().hex[:8].upper()}",
            specimen_type=payload.specimen_type,
            collected_by_user_id=principal.user_id,
            collected_at=now,
            processing_status="collected",
            rejection_status="none",
            collection_attempt=1,
            lifecycle_history=[
                {
                    "event": "collected",
                    "actor_id": principal.user_id,
                    "at": now.isoformat(),
                    "notes": "Initial specimen collection",
                }
            ],
        )
        order.status = "sample_collected"
        self.session.add(sample)
        self.session.flush()
        self.session.refresh(sample)
        return sample

    def _get_latest_sample_for_order(self, organization_id: str, order_id: str) -> LabSample | None:
        return self.session.scalar(
            select(LabSample)
            .where(LabSample.organization_id == organization_id, LabSample.lab_order_id == order_id)
            .order_by(LabSample.collection_attempt.desc(), LabSample.collected_at.desc())
        )

    def reject_specimen(
        self,
        principal: AuthenticatedPrincipal,
        sample_id: str,
        *,
        reason: str,
        require_recollection: bool = True,
    ) -> LabSample:
        sample = self.sample_repo.get_by_id(sample_id, principal.organization_id)
        order = self.order_repo.get_by_id(sample.lab_order_id, principal.organization_id)
        if sample.rejection_status == "rejected":
            raise ValidationConflictError("Specimen has already been rejected.")
        if order.status == "released":
            raise ValidationConflictError("Cannot reject specimen after clinical report release.")

        now = datetime.now(timezone.utc)
        sample.rejection_status = "rejected"
        sample.rejection_reason = reason
        sample.rejected_by_user_id = principal.user_id
        sample.rejected_at = now
        sample.recollection_required = require_recollection
        sample.processing_status = "rejected"
        sample.lifecycle_history = [
            *list(sample.lifecycle_history or []),
            {
                "event": "rejected",
                "actor_id": principal.user_id,
                "at": now.isoformat(),
                "notes": reason,
            },
        ]
        order.status = "recollection_required" if require_recollection else "specimen_rejected"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_SPECIMEN_REJECTED",
            resource_type="LabSample",
            resource_id=sample.id,
            details={"order_id": order.id, "reason": reason, "recollection_required": require_recollection},
        )
        return sample

    def request_recollection(
        self,
        principal: AuthenticatedPrincipal,
        sample_id: str,
        *,
        reason: str,
    ) -> LabSample:
        sample = self.sample_repo.get_by_id(sample_id, principal.organization_id)
        order = self.order_repo.get_by_id(sample.lab_order_id, principal.organization_id)
        if order.status == "released":
            raise ValidationConflictError("Cannot request recollection after clinical report release.")

        now = datetime.now(timezone.utc)
        sample.recollection_required = True
        sample.lifecycle_history = [
            *list(sample.lifecycle_history or []),
            {
                "event": "recollection_requested",
                "actor_id": principal.user_id,
                "at": now.isoformat(),
                "notes": reason,
            },
        ]
        order.status = "recollection_required"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_RECOLLECTION_REQUESTED",
            resource_type="LabSample",
            resource_id=sample.id,
            details={"order_id": order.id, "reason": reason},
        )
        return sample

    def record_recollection(
        self,
        principal: AuthenticatedPrincipal,
        parent_sample_id: str,
        payload: LabSampleCreate,
    ) -> LabSample:
        parent = self.sample_repo.get_by_id(parent_sample_id, principal.organization_id)
        if parent.rejection_status != "rejected" and not parent.recollection_required:
            raise ValidationConflictError("Recollection requires a rejected specimen or active recollection request.")

        existing_child = self.session.scalar(
            select(LabSample).where(
                LabSample.organization_id == principal.organization_id,
                LabSample.parent_specimen_id == parent.id,
            )
        )
        if existing_child is not None:
            raise ValidationConflictError("Recollection specimen has already been logged for this parent specimen.")

        now = datetime.now(timezone.utc)
        next_attempt = parent.collection_attempt + 1
        child = LabSample(
            organization_id=principal.organization_id,
            lab_order_id=parent.lab_order_id,
            sample_barcode=payload.sample_barcode or f"SMP-{uuid.uuid4().hex[:8].upper()}",
            specimen_type=payload.specimen_type or parent.specimen_type,
            collected_by_user_id=principal.user_id,
            collected_at=now,
            processing_status="collected",
            rejection_status="none",
            recollection_required=False,
            parent_specimen_id=parent.id,
            collection_attempt=next_attempt,
            lifecycle_history=[
                {
                    "event": "recollected",
                    "actor_id": principal.user_id,
                    "at": now.isoformat(),
                    "notes": f"Recollection attempt #{next_attempt} (parent {parent.sample_barcode})",
                }
            ],
        )
        parent.recollection_required = False
        order = self.order_repo.get_by_id(parent.lab_order_id, principal.organization_id)
        order.status = "sample_collected"
        self.session.add(child)
        self.session.flush()
        self.session.refresh(child)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_SPECIMEN_RECOLLECTED",
            resource_type="LabSample",
            resource_id=child.id,
            details={"parent_specimen_id": parent.id, "attempt": next_attempt},
        )
        return child

    def enter_draft_result(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: LabResultEntryCreate,
    ) -> LabResult:
        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        latest_sample = self._get_latest_sample_for_order(principal.organization_id, order.id)
        if latest_sample is not None and latest_sample.rejection_status == "rejected":
            raise ClinicalSafetyError("Cannot enter results on a rejected specimen; record recollection first.")

        test = self.catalog_repo.get_by_id(order.test_id, principal.organization_id)

        is_abnormal = False
        is_critical = False
        critical_classification = "none"
        criticality_reason: str | None = None
        if payload.value_numeric is not None:
            v = payload.value_numeric
            if (test.ref_low is not None and v < test.ref_low) or (test.ref_high is not None and v > test.ref_high):
                is_abnormal = True
            if test.critical_low is not None and v <= test.critical_low:
                is_critical = True
                is_abnormal = True
                critical_classification = "critical_low"
                criticality_reason = f"Observed {v} {test.unit or ''} <= critical low ({test.critical_low})."
            elif test.critical_high is not None and v >= test.critical_high:
                is_critical = True
                is_abnormal = True
                critical_classification = "critical_high"
                criticality_reason = f"Observed {v} {test.unit or ''} >= critical high ({test.critical_high})."

        result = LabResult(
            organization_id=principal.organization_id,
            lab_order_id=order.id,
            value_numeric=payload.value_numeric,
            value_text=payload.value_text,
            unit=test.unit,
            is_abnormal=is_abnormal,
            is_critical=is_critical,
            critical_escalated=is_critical,
            critical_classification=critical_classification,
            criticality_reason=criticality_reason,
            acknowledgment_status="pending" if is_critical else "not_required",
            escalation_status="escalated" if is_critical else "none",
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
                details={"order_id": order.id, "classification": critical_classification},
            )
        return result

    def verify_and_release(self, principal: AuthenticatedPrincipal, result_id: str, *, release: bool = True) -> LabResult:
        result = self.result_repo.get_by_id(result_id, principal.organization_id)
        order = self.order_repo.get_by_id(result.lab_order_id, principal.organization_id)

        latest_sample = self._get_latest_sample_for_order(principal.organization_id, order.id)
        if latest_sample is not None and latest_sample.rejection_status == "rejected":
            raise ClinicalSafetyError("Cannot validate or release results for a rejected specimen.")

        unresolved_qc = self.session.scalar(
            select(LabQualityControlRun).where(
                LabQualityControlRun.organization_id == principal.organization_id,
                LabQualityControlRun.test_id == order.test_id,
                LabQualityControlRun.qc_status == "rejected",
            )
        )
        if unresolved_qc is not None:
            raise ClinicalSafetyError(
                "Result cannot be validated or released while unresolved QC rejection exists for this test."
            )

        now = datetime.now(timezone.utc)
        result.verified_by_user_id = principal.user_id
        result.verified_at = now
        result.result_status = "released" if release else "verified"
        if release:
            result.released_at = now

        order.status = "released" if release else "verified"
        self.session.flush()
        return result

    def list_critical_results(
        self,
        organization_id: str,
        *,
        acknowledgment_status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[LabResult], int]:
        stmt = select(LabResult).where(
            LabResult.organization_id == organization_id,
            LabResult.is_critical.is_(True),
        )
        if acknowledgment_status:
            stmt = stmt.where(LabResult.acknowledgment_status == acknowledgment_status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(
            self.session.scalars(
                stmt.order_by(LabResult.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()
        )
        return rows, int(total)

    def acknowledge_critical_result(
        self,
        principal: AuthenticatedPrincipal,
        result_id: str,
        *,
        notes: str | None = None,
    ) -> LabResult:
        if principal.role not in {"doctor", "emergency_clinician", "super_admin"}:
            raise AuthorizationError("Only an authorized clinician may acknowledge critical laboratory results.")

        result = self.result_repo.get_by_id(result_id, principal.organization_id)
        if not result.is_critical:
            raise ClinicalSafetyError("Only critical laboratory results require clinician acknowledgment.")
        if result.acknowledgment_status == "acknowledged":
            raise ValidationConflictError("Critical laboratory result has already been acknowledged.")

        now = datetime.now(timezone.utc)
        result.acknowledgment_status = "acknowledged"
        result.escalation_status = "acknowledged"
        result.acknowledged_by_user_id = principal.user_id
        result.acknowledged_at = now
        if notes:
            result.comments = f"{result.comments}\n[Ack] {notes}".strip() if result.comments else f"[Ack] {notes}"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_CRITICAL_RESULT_ACKNOWLEDGED",
            resource_type="LabResult",
            resource_id=result.id,
            details={"order_id": result.lab_order_id},
        )
        return result

    def create_qc_run(self, principal: AuthenticatedPrincipal, payload: LabQCRunCreate) -> LabQualityControlRun:
        test = self.catalog_repo.get_by_id(payload.test_id, principal.organization_id)
        performed_at = payload.performed_at or datetime.now(timezone.utc)
        z_score = round((payload.observed_value - payload.target_mean) / payload.target_sd, 4)
        expected_low = round(payload.target_mean - 2.0 * payload.target_sd, 4)
        expected_high = round(payload.target_mean + 2.0 * payload.target_sd, 4)

        prior_runs = list(
            self.session.scalars(
                select(LabQualityControlRun)
                .where(
                    LabQualityControlRun.organization_id == principal.organization_id,
                    LabQualityControlRun.test_id == test.id,
                    LabQualityControlRun.analyzer_id == payload.analyzer_id,
                    LabQualityControlRun.control_level == payload.control_level,
                )
                .order_by(LabQualityControlRun.performed_at.desc(), LabQualityControlRun.created_at.desc())
                .limit(20)
            ).all()
        )
        consecutive_prev_z: list[float] = []
        for run in prior_runs:
            if run.qc_status == "resolved":
                break
            consecutive_prev_z.append(run.z_score)

        qc_status, violations = evaluate_westgard_rules(z_score, consecutive_prev_z)
        qc_run = LabQualityControlRun(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            test_id=test.id,
            analyzer_id=payload.analyzer_id,
            control_material_id=payload.control_material_id,
            control_level=payload.control_level,
            target_mean=payload.target_mean,
            target_sd=payload.target_sd,
            expected_low=expected_low,
            expected_high=expected_high,
            observed_value=payload.observed_value,
            z_score=z_score,
            qc_status=qc_status,
            westgard_violations=violations,
            performed_by_user_id=principal.user_id,
            performed_at=performed_at,
        )
        created = self.qc_repo.create(qc_run)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_QC_RUN_RECORDED",
            resource_type="LabQualityControlRun",
            resource_id=created.id,
            details={"qc_status": qc_status, "westgard_violations": violations, "z_score": z_score},
        )
        return created

    def list_qc_runs(
        self,
        organization_id: str,
        *,
        test_id: str | None = None,
        analyzer_id: str | None = None,
        qc_status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[LabQualityControlRun], int]:
        stmt = select(LabQualityControlRun).where(LabQualityControlRun.organization_id == organization_id)
        if test_id:
            stmt = stmt.where(LabQualityControlRun.test_id == test_id)
        if analyzer_id:
            stmt = stmt.where(LabQualityControlRun.analyzer_id == analyzer_id)
        if qc_status:
            stmt = stmt.where(LabQualityControlRun.qc_status == qc_status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(
            self.session.scalars(
                stmt.order_by(LabQualityControlRun.performed_at.desc(), LabQualityControlRun.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return rows, int(total)

    def review_qc_run(
        self,
        principal: AuthenticatedPrincipal,
        qc_run_id: str,
        payload: LabQCReviewRequest,
    ) -> LabQualityControlRun:
        qc_run = self.qc_repo.get_by_id(qc_run_id, principal.organization_id)
        if qc_run.qc_status not in {"warning", "rejected"}:
            raise ValidationConflictError("Only QC warning or rejection runs require supervisor review.")
        qc_run.qc_status = payload.resolution_status
        qc_run.reviewed_by_user_id = principal.user_id
        qc_run.reviewed_at = datetime.now(timezone.utc)
        qc_run.review_notes = payload.review_notes
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="LAB_QC_VIOLATION_REVIEWED",
            resource_type="LabQualityControlRun",
            resource_id=qc_run.id,
            details={"resolution_status": payload.resolution_status},
        )
        return qc_run

    def list_worklist(
        self,
        organization_id: str,
        *,
        q: str | None = None,
        status_filter: str | None = None,
        priority: str | None = None,
        test_id: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict], int]:
        stmt = (
            select(LabOrder, LabTestCatalog)
            .join(LabTestCatalog, LabOrder.test_id == LabTestCatalog.id)
            .where(LabOrder.organization_id == organization_id)
        )
        if q:
            like_q = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    LabOrder.order_number.ilike(like_q),
                    LabOrder.patient_id.ilike(like_q),
                    LabTestCatalog.test_code.ilike(like_q),
                    LabTestCatalog.name.ilike(like_q),
                )
            )
        if status_filter:
            stmt = stmt.where(LabOrder.status == status_filter)
        if priority:
            stmt = stmt.where(LabOrder.priority == priority)
        if test_id:
            stmt = stmt.where(LabOrder.test_id == test_id)

        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.session.execute(
            stmt.order_by(LabOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        ).all()

        items: list[dict] = []
        for order, test in rows:
            sample = self._get_latest_sample_for_order(organization_id, order.id)
            result = self.session.scalar(
                select(LabResult)
                .where(LabResult.organization_id == organization_id, LabResult.lab_order_id == order.id)
                .order_by(LabResult.created_at.desc())
            )
            items.append(
                {
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "patient_id": order.patient_id,
                    "test_id": test.id,
                    "test_code": test.test_code,
                    "test_name": test.name,
                    "priority": order.priority,
                    "order_status": order.status,
                    "ordered_at": order.created_at,
                    "latest_sample_id": sample.id if sample else None,
                    "latest_sample_barcode": sample.sample_barcode if sample else None,
                    "sample_rejection_status": sample.rejection_status if sample else None,
                    "recollection_required": sample.recollection_required if sample else False,
                    "collection_attempt": sample.collection_attempt if sample else None,
                    "latest_result_id": result.id if result else None,
                    "latest_result_status": result.result_status if result else None,
                    "is_critical": result.is_critical if result else False,
                    "acknowledgment_status": result.acknowledgment_status if result else None,
                }
            )
        return items, int(total)

    def get_tat_analytics(
        self,
        organization_id: str,
        *,
        reference_time: datetime | None = None,
    ) -> dict:
        now = _as_utc(reference_time) if reference_time else datetime.now(timezone.utc)
        orders = list(
            self.session.scalars(select(LabOrder).where(LabOrder.organization_id == organization_id)).all()
        )
        tests_map = {
            t.id: t.test_code
            for t in self.session.scalars(
                select(LabTestCatalog).where(LabTestCatalog.organization_id == organization_id)
            ).all()
        }
        results = list(
            self.session.scalars(select(LabResult).where(LabResult.organization_id == organization_id)).all()
        )
        samples = list(
            self.session.scalars(select(LabSample).where(LabSample.organization_id == organization_id)).all()
        )
        qc_runs = list(
            self.session.scalars(
                select(LabQualityControlRun).where(LabQualityControlRun.organization_id == organization_id)
            ).all()
        )

        result_by_order: dict[str, LabResult] = {}
        for r in results:
            result_by_order[r.lab_order_id] = r

        sla_minutes = {"stat": 60.0, "urgent": 180.0, "routine": 1440.0}
        tat_minutes: list[float] = []
        missing_tat_count = 0
        overdue_orders_count = 0
        volume_breakdown: dict[str, int] = {}

        for o in orders:
            code = tests_map.get(o.test_id, "UNKNOWN")
            volume_breakdown[code] = volume_breakdown.get(code, 0) + 1
            res = result_by_order.get(o.id)
            if res is not None and res.released_at is not None and o.created_at is not None:
                delta_min = (_as_utc(res.released_at) - _as_utc(o.created_at)).total_seconds() / 60.0
                tat_minutes.append(max(0.0, round(delta_min, 2)))
            else:
                missing_tat_count += 1
                if o.status not in {"released", "specimen_rejected", "cancelled"} and o.created_at is not None:
                    age_min = (_as_utc(now) - _as_utc(o.created_at)).total_seconds() / 60.0
                    if age_min > sla_minutes.get(o.priority, 1440.0):
                        overdue_orders_count += 1

        tat_sorted = sorted(tat_minutes)
        total_samples = len(samples)
        rejected_samples = sum(1 for s in samples if s.rejection_status == "rejected")
        recollected_samples = sum(1 for s in samples if s.parent_specimen_id is not None)

        total_qc = len(qc_runs)
        rejected_qc = sum(1 for q in qc_runs if q.qc_status == "rejected" or "1_3s" in (q.westgard_violations or []))

        critical_results = [r for r in results if r.is_critical]
        acked_critical = sum(1 for r in critical_results if r.acknowledgment_status == "acknowledged")

        return {
            "total_orders": len(orders),
            "completed_with_tat_count": len(tat_sorted),
            "incomplete_or_missing_timestamp_count": missing_tat_count,
            "average_tat_minutes": round(statistics.mean(tat_sorted), 2) if tat_sorted else None,
            "median_tat_minutes": round(statistics.median(tat_sorted), 2) if tat_sorted else None,
            "p90_tat_minutes": _percentile(tat_sorted, 90.0) if tat_sorted else None,
            "overdue_orders_count": overdue_orders_count,
            "test_volume_breakdown": volume_breakdown,
            "total_samples": total_samples,
            "specimen_rejection_rate_pct": round((rejected_samples / total_samples) * 100.0, 2) if total_samples else 0.0,
            "recollection_rate_pct": round((recollected_samples / total_samples) * 100.0, 2) if total_samples else 0.0,
            "total_qc_runs": total_qc,
            "qc_rejection_rate_pct": round((rejected_qc / total_qc) * 100.0, 2) if total_qc else 0.0,
            "total_critical_results": len(critical_results),
            "critical_acknowledgment_rate_pct": (
                round((acked_critical / len(critical_results)) * 100.0, 2) if critical_results else 0.0
            ),
            "metric_definitions": {
                "order_to_release_tat": "LabResult.released_at minus LabOrder.created_at in minutes (only completed orders with both timestamps)",
                "overdue_sla_minutes": sla_minutes,
            },
        }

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
        self.batch_repo = TenantScopedRepository(MedicineBatch, session)
        self.dispense_repo = TenantScopedRepository(PharmacyDispenseRecord, session)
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

    def list_medicines(self, organization_id: str) -> list[MedicineInventoryItem]:
        """List active pharmacy formulary medicines ordered by generic name."""
        return list(
            self.session.scalars(
                select(MedicineInventoryItem)
                .where(
                    MedicineInventoryItem.organization_id == organization_id,
                    MedicineInventoryItem.is_deleted.is_(False),
                )
                .order_by(MedicineInventoryItem.generic_name, MedicineInventoryItem.sku)
            ).all()
        )

    def list_low_stock_medicines(self, organization_id: str) -> list[dict]:
        """Return medicines whose unexpired available stock is at or below reorder_level."""
        today = date.today()
        medicines = self.list_medicines(organization_id)
        batches = list(
            self.session.scalars(
                select(MedicineBatch).where(
                    MedicineBatch.organization_id == organization_id,
                    MedicineBatch.expiry_date >= today,
                    MedicineBatch.quantity_available > 0,
                )
            ).all()
        )
        qty_by_med: dict[str, int] = {}
        for batch in batches:
            qty_by_med[batch.medicine_id] = qty_by_med.get(batch.medicine_id, 0) + batch.quantity_available

        low_stock: list[dict] = []
        for med in medicines:
            available = qty_by_med.get(med.id, 0)
            if available <= med.reorder_level:
                low_stock.append(
                    {
                        "medicine_id": med.id,
                        "sku": med.sku,
                        "brand_name": med.brand_name,
                        "generic_name": med.generic_name,
                        "reorder_level": med.reorder_level,
                        "unexpired_quantity": available,
                        "deficit": max(0, med.reorder_level - available),
                    }
                )
        return low_stock

    def get_inventory_summary(self, organization_id: str, *, within_days: int = 30) -> dict:
        """Aggregate unexpired stock, expired-at-risk stock, expiring batches, and low-stock SKUs."""
        today = date.today()
        medicines = self.list_medicines(organization_id)
        batches = list(
            self.session.scalars(
                select(MedicineBatch).where(
                    MedicineBatch.organization_id == organization_id,
                    MedicineBatch.quantity_available > 0,
                )
            ).all()
        )
        unexpired_total = sum(b.quantity_available for b in batches if b.expiry_date >= today)
        expired_total = sum(b.quantity_available for b in batches if b.expiry_date < today)
        expiring_soon = self.list_expiring_batches(organization_id, within_days=within_days)
        low_stock = self.list_low_stock_medicines(organization_id)
        return {
            "total_skus": len(medicines),
            "total_unexpired_units": unexpired_total,
            "expired_units_at_risk": expired_total,
            "expiring_soon_batch_count": len(expiring_soon),
            "low_stock_sku_count": len(low_stock),
            "within_days": within_days,
        }

    def return_dispense(
        self,
        principal: AuthenticatedPrincipal,
        dispense_id: str,
        *,
        reason: str,
    ) -> PharmacyDispenseRecord:
        """Process a pharmacy dispense return, restocking only unexpired batches."""
        record = self.dispense_repo.get_by_id(dispense_id, principal.organization_id)
        if record.is_returned:
            raise ValidationConflictError("Dispense record has already been returned.")

        batch = self.batch_repo.get_by_id(record.batch_id, principal.organization_id)
        restocked = False
        if batch.expiry_date >= date.today():
            batch.quantity_available += record.quantity_dispensed
            restocked = True

        record.is_returned = True
        self.session.flush()
        self.session.refresh(record)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PHARMACY_DISPENSE_RETURNED",
            resource_type="PharmacyDispenseRecord",
            resource_id=record.id,
            details={
                "dispense_number": record.dispense_number,
                "batch_id": batch.id,
                "quantity": record.quantity_dispensed,
                "restocked_to_inventory": restocked,
                "reason": reason,
            },
        )
        return record
