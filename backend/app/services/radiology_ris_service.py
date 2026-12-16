"""Service layer for Radiology Information System (RIS) workflows, PACS metadata, reporting, and analytics."""

from __future__ import annotations

from datetime import date, datetime, timezone
import re
import statistics
import threading

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import AuthorizationError, ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.auth import User
from backend.app.models.enterprise import ImagingOrder
from backend.app.models.radiology_ris import (
    CriticalImagingFinding,
    PacsInstanceMetadata,
    PacsSeriesMetadata,
    PacsStudyMetadata,
    RadiologyModality,
    RadiologyReportVersion,
    RadiologySchedule,
)
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.radiology_ris import (
    CriticalFindingCreate,
    ModalityCreate,
    ModalityStatusUpdate,
    PacsInstanceCreate,
    PacsSeriesCreate,
    PacsStudyCreate,
    RadiologyAddendumRequest,
    RadiologyPreliminaryReportRequest,
    RadiologyRescheduleRequest,
    RadiologyScheduleCreate,
    RadiologyVerifyReportRequest,
)
from backend.app.services.audit_service import AuditService

_DICOM_UID_PATTERN = re.compile(r"^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*))+$")
_MODALITY_LOCKS_GUARD = threading.Lock()
_MODALITY_LOCKS: dict[str, threading.Lock] = {}


def _modality_lock(modality_id: str) -> threading.Lock:
    with _MODALITY_LOCKS_GUARD:
        lock = _MODALITY_LOCKS.get(modality_id)
        if lock is None:
            lock = threading.Lock()
            _MODALITY_LOCKS[modality_id] = lock
        return lock

ALLOWED_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "ordered": {"scheduled", "acquired", "cancelled"},
    "scheduled": {"acquired", "cancelled"},
    "acquired": {"preliminary", "verified"},
    "preliminary": {"verified"},
    "verified": {"addendum"},
    "addendum": {"addendum"},
    "cancelled": set(),
}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def validate_dicom_uid(uid: str) -> None:
    """Validate DICOM UID syntax per PS3.5 (numeric dot-separated components, no leading zeros, <= 64 chars)."""
    if not uid or len(uid) > 64 or not _DICOM_UID_PATTERN.match(uid):
        raise ClinicalSafetyError(f"Invalid DICOM UID format '{uid}'.")


class RadiologyRisService:
    """Handles RIS modalities, conflict-safe scheduling, order state machine, PACS sandbox, reporting, and KPIs."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.order_repo = TenantScopedRepository(ImagingOrder, session)
        self.modality_repo = TenantScopedRepository(RadiologyModality, session)
        self.schedule_repo = TenantScopedRepository(RadiologySchedule, session)
        self.study_repo = TenantScopedRepository(PacsStudyMetadata, session)
        self.series_repo = TenantScopedRepository(PacsSeriesMetadata, session)
        self.finding_repo = TenantScopedRepository(CriticalImagingFinding, session)
        self.user_repo = TenantScopedRepository(User, session)
        self.audit = AuditService(session)

    # ------------------------------------------------------------------
    # Modalities
    # ------------------------------------------------------------------
    def create_modality(self, principal: AuthenticatedPrincipal, payload: ModalityCreate) -> RadiologyModality:
        dup = self.session.scalar(
            select(RadiologyModality).where(
                RadiologyModality.organization_id == principal.organization_id,
                RadiologyModality.modality_code == payload.modality_code,
                RadiologyModality.is_deleted.is_(False),
            )
        )
        if dup is not None:
            raise ValidationConflictError(f"Modality code '{payload.modality_code}' already exists.")
        modality = RadiologyModality(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            **payload.model_dump(),
        )
        created = self.modality_repo.create(modality)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_MODALITY_CREATED",
            resource_type="RadiologyModality",
            resource_id=created.id,
            details={"modality_code": payload.modality_code, "modality_type": payload.modality_type},
        )
        return created

    def list_modalities(
        self,
        organization_id: str,
        *,
        modality_type: str | None = None,
        available_only: bool = False,
    ) -> list[RadiologyModality]:
        stmt = select(RadiologyModality).where(
            RadiologyModality.organization_id == organization_id,
            RadiologyModality.is_deleted.is_(False),
        )
        if modality_type:
            stmt = stmt.where(RadiologyModality.modality_type == modality_type)
        if available_only:
            stmt = stmt.where(
                RadiologyModality.operational_status == "active",
                RadiologyModality.is_available.is_(True),
                RadiologyModality.maintenance_status == "none",
            )
        return list(self.session.scalars(stmt.order_by(RadiologyModality.modality_code)).all())

    def update_modality_status(
        self,
        principal: AuthenticatedPrincipal,
        modality_id: str,
        payload: ModalityStatusUpdate,
    ) -> RadiologyModality:
        modality = self.modality_repo.get_by_id(modality_id, principal.organization_id)
        if payload.operational_status is not None:
            modality.operational_status = payload.operational_status
        if payload.maintenance_status is not None:
            modality.maintenance_status = payload.maintenance_status
        if payload.is_available is not None:
            modality.is_available = payload.is_available
        if modality.operational_status != "active" or modality.maintenance_status in {"in_maintenance", "calibration_due"}:
            modality.is_available = False
        modality.updated_by = principal.user_id
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_MODALITY_UPDATED",
            resource_type="RadiologyModality",
            resource_id=modality.id,
            details={"operational_status": modality.operational_status, "maintenance_status": modality.maintenance_status},
        )
        return modality

    def get_modality_availability(
        self,
        organization_id: str,
        modality_id: str,
        *,
        target_date: date,
    ) -> dict:
        modality = self.modality_repo.get_by_id(modality_id, organization_id)
        schedules = list(
            self.session.scalars(
                select(RadiologySchedule)
                .where(
                    RadiologySchedule.organization_id == organization_id,
                    RadiologySchedule.modality_id == modality.id,
                    RadiologySchedule.schedule_date == target_date,
                    RadiologySchedule.scheduling_status.in_(["scheduled", "rescheduled"]),
                )
                .order_by(RadiologySchedule.start_time.asc())
            ).all()
        )
        bookable = (
            modality.operational_status == "active"
            and modality.is_available
            and modality.maintenance_status in {"none", "scheduled"}
        )
        return {
            "modality_id": modality.id,
            "modality_code": modality.modality_code,
            "target_date": target_date.isoformat(),
            "bookable": bookable,
            "operational_status": modality.operational_status,
            "maintenance_status": modality.maintenance_status,
            "booked_windows": [
                {"schedule_id": s.id, "start_time": s.start_time.isoformat(), "end_time": s.end_time.isoformat()}
                for s in schedules
            ],
        }

    # ------------------------------------------------------------------
    # Scheduling & Conflict Prevention
    # ------------------------------------------------------------------
    def _assert_modality_bookable_and_free(
        self,
        organization_id: str,
        modality: RadiologyModality,
        start: datetime,
        end: datetime,
        *,
        exclude_schedule_id: str | None = None,
    ) -> None:
        if end <= start:
            raise ValidationConflictError("Schedule end_time must be after start_time.")
        if (
            modality.operational_status != "active"
            or not modality.is_available
            or modality.maintenance_status in {"in_maintenance", "calibration_due"}
        ):
            raise ValidationConflictError("Selected imaging modality is offline or under maintenance.")

        # Acquire database row lock on parent modality when supported (PostgreSQL) & refresh session snapshot
        self.session.expire_all()
        self.session.scalar(
            select(RadiologyModality).where(RadiologyModality.id == modality.id).with_for_update()
        )
        existing = self.session.scalars(
            select(RadiologySchedule)
            .where(
                RadiologySchedule.organization_id == organization_id,
                RadiologySchedule.modality_id == modality.id,
                RadiologySchedule.scheduling_status.in_(["scheduled", "rescheduled"]),
            )
            .with_for_update()
        ).all()
        for ex in existing:
            if exclude_schedule_id and ex.id == exclude_schedule_id:
                continue
            if start < _as_utc(ex.end_time) and end > _as_utc(ex.start_time):
                raise ValidationConflictError(
                    "Modality already has a conflicting scheduled imaging slot.",
                    details={"conflicting_schedule_id": ex.id},
                )

    def detect_schedule_conflicts(
        self,
        organization_id: str,
        *,
        modality_id: str,
        start_time: datetime,
        end_time: datetime,
    ) -> dict:
        modality = self.modality_repo.get_by_id(modality_id, organization_id)
        start, end = _as_utc(start_time), _as_utc(end_time)
        existing = self.session.scalars(
            select(RadiologySchedule).where(
                RadiologySchedule.organization_id == organization_id,
                RadiologySchedule.modality_id == modality.id,
                RadiologySchedule.scheduling_status.in_(["scheduled", "rescheduled"]),
            )
        ).all()
        conflicts = [
            s.id for s in existing if start < _as_utc(s.end_time) and end > _as_utc(s.start_time)
        ]
        return {
            "modality_id": modality.id,
            "has_conflict": len(conflicts) > 0,
            "conflicting_schedule_ids": conflicts,
            "modality_bookable": modality.operational_status == "active" and modality.is_available,
        }

    def schedule_imaging(
        self,
        principal: AuthenticatedPrincipal,
        payload: RadiologyScheduleCreate,
    ) -> RadiologySchedule:
        order = self.order_repo.get_by_id(payload.imaging_order_id, principal.organization_id)
        if order.status in {"verified", "addendum", "cancelled"}:
            raise ValidationConflictError(f"Cannot schedule imaging order in '{order.status}' state.")

        active_sched = self.session.scalar(
            select(RadiologySchedule).where(
                RadiologySchedule.organization_id == principal.organization_id,
                RadiologySchedule.imaging_order_id == order.id,
                RadiologySchedule.scheduling_status.in_(["scheduled", "rescheduled"]),
            )
        )
        if active_sched is not None:
            raise ValidationConflictError("Imaging order already has an active schedule; use reschedule instead.")

        modality = self.modality_repo.get_by_id(payload.modality_id, principal.organization_id)
        if modality.modality_type != order.modality:
            raise ValidationConflictError(
                f"Modality type mismatch: order requires '{order.modality}', selected '{modality.modality_type}'."
            )

        start, end = _as_utc(payload.start_time), _as_utc(payload.end_time)
        with _modality_lock(modality.id):
            self._assert_modality_bookable_and_free(principal.organization_id, modality, start, end)

            sched = RadiologySchedule(
                organization_id=principal.organization_id,
                created_by=principal.user_id,
                imaging_order_id=order.id,
                modality_id=modality.id,
                schedule_date=start.date(),
                start_time=start,
                end_time=end,
                assigned_technician_id=payload.assigned_technician_id,
                assigned_radiologist_id=payload.assigned_radiologist_id,
                scheduling_status="scheduled",
            )
            created = self.schedule_repo.create(sched)

            self._record_order_transition(
                order,
                principal,
                target_status="scheduled",
                assigned_radiologist_id=payload.assigned_radiologist_id,
                assigned_technician_id=payload.assigned_technician_id,
                notes=f"Scheduled on {modality.modality_code}",
            )
            order.scheduled_at = start
            self.session.flush()
            self.audit.record(
                organization_id=principal.organization_id,
                actor_id=principal.user_id,
                actor_role=principal.role,
                action="RADIOLOGY_IMAGING_SCHEDULED",
                resource_type="RadiologySchedule",
                resource_id=created.id,
                details={"order_id": order.id, "modality_id": modality.id},
            )
            self.session.commit()
            self.session.refresh(created)
        return created

    def reschedule_imaging(
        self,
        principal: AuthenticatedPrincipal,
        schedule_id: str,
        payload: RadiologyRescheduleRequest,
    ) -> RadiologySchedule:
        sched = self.schedule_repo.get_by_id(schedule_id, principal.organization_id)
        if sched.scheduling_status in {"cancelled", "completed"}:
            raise ValidationConflictError(f"Cannot reschedule booking in '{sched.scheduling_status}' state.")

        order = self.order_repo.get_by_id(sched.imaging_order_id, principal.organization_id)
        modality_id = payload.modality_id or sched.modality_id
        modality = self.modality_repo.get_by_id(modality_id, principal.organization_id)
        if modality.modality_type != order.modality:
            raise ValidationConflictError("Target modality type does not match order modality.")

        start, end = _as_utc(payload.start_time), _as_utc(payload.end_time)
        with _modality_lock(modality.id):
            self._assert_modality_bookable_and_free(
                principal.organization_id,
                modality,
                start,
                end,
                exclude_schedule_id=sched.id,
            )
            sched.modality_id = modality.id
            sched.schedule_date = start.date()
            sched.start_time = start
            sched.end_time = end
            sched.scheduling_status = "rescheduled"
            sched.reschedule_count += 1
            if payload.assigned_technician_id is not None:
                sched.assigned_technician_id = payload.assigned_technician_id
                order.assigned_technician_id = payload.assigned_technician_id
            if payload.assigned_radiologist_id is not None:
                sched.assigned_radiologist_id = payload.assigned_radiologist_id
                order.assigned_radiologist_id = payload.assigned_radiologist_id
            order.scheduled_at = start
            self.session.flush()
            self.audit.record(
                organization_id=principal.organization_id,
                actor_id=principal.user_id,
                actor_role=principal.role,
                action="RADIOLOGY_SCHEDULE_RESCHEDULED",
                resource_type="RadiologySchedule",
                resource_id=sched.id,
                details={"reschedule_count": sched.reschedule_count},
            )
            self.session.commit()
            self.session.refresh(sched)
        return sched

    def cancel_schedule(
        self,
        principal: AuthenticatedPrincipal,
        schedule_id: str,
        *,
        reason: str,
    ) -> RadiologySchedule:
        sched = self.schedule_repo.get_by_id(schedule_id, principal.organization_id)
        if sched.scheduling_status == "cancelled":
            raise ValidationConflictError("Schedule is already cancelled.")
        if sched.scheduling_status == "completed":
            raise ValidationConflictError("Completed imaging schedule cannot be cancelled.")

        now = datetime.now(timezone.utc)
        sched.scheduling_status = "cancelled"
        sched.cancellation_reason = reason
        sched.cancelled_at = now

        order = self.order_repo.get_by_id(sched.imaging_order_id, principal.organization_id)
        if order.status == "scheduled":
            order.transition_history = [
                *list(order.transition_history or []),
                {
                    "from_status": "scheduled",
                    "to_status": "ordered",
                    "actor_id": principal.user_id,
                    "actor_role": principal.role,
                    "at": now.isoformat(),
                    "notes": f"Schedule cancelled: {reason}",
                },
            ]
            order.status = "ordered"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_SCHEDULE_CANCELLED",
            resource_type="RadiologySchedule",
            resource_id=sched.id,
            details={"reason": reason},
        )
        return sched

    def list_schedules(
        self,
        organization_id: str,
        *,
        modality_id: str | None = None,
        schedule_date: date | None = None,
    ) -> list[RadiologySchedule]:
        stmt = select(RadiologySchedule).where(RadiologySchedule.organization_id == organization_id)
        if modality_id:
            stmt = stmt.where(RadiologySchedule.modality_id == modality_id)
        if schedule_date:
            stmt = stmt.where(RadiologySchedule.schedule_date == schedule_date)
        return list(self.session.scalars(stmt.order_by(RadiologySchedule.start_time.asc())).all())

    # ------------------------------------------------------------------
    # State Machine, Worklist, and Versioned Reporting
    # ------------------------------------------------------------------
    def _record_order_transition(
        self,
        order: ImagingOrder,
        principal: AuthenticatedPrincipal,
        *,
        target_status: str,
        assigned_radiologist_id: str | None = None,
        assigned_technician_id: str | None = None,
        notes: str | None = None,
    ) -> None:
        current = order.status.lower()
        target = target_status.lower()
        if current == target and target != "addendum":
            raise ValidationConflictError(f"Imaging order is already in '{target}' state.")
        allowed = ALLOWED_ORDER_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise ValidationConflictError(
                f"Invalid radiology transition '{current}' -> '{target}'."
            )

        now = datetime.now(timezone.utc)
        order.status = target
        if assigned_radiologist_id is not None:
            order.assigned_radiologist_id = assigned_radiologist_id
        if assigned_technician_id is not None:
            order.assigned_technician_id = assigned_technician_id
        if target == "acquired":
            order.acquired_at = now
        elif target == "preliminary":
            order.preliminary_at = now
        elif target == "verified":
            order.verified_at = now

        order.transition_history = [
            *list(order.transition_history or []),
            {
                "from_status": current,
                "to_status": target,
                "actor_id": principal.user_id,
                "actor_role": principal.role,
                "at": now.isoformat(),
                "notes": notes,
            },
        ]

    def transition_order(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        *,
        target_status: str,
        assigned_radiologist_id: str | None = None,
        assigned_technician_id: str | None = None,
        examination_technique: str | None = None,
        notes: str | None = None,
    ) -> ImagingOrder:
        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        target = target_status.lower()

        if target in {"verified", "addendum"} and principal.role not in {"radiologist", "super_admin"}:
            raise AuthorizationError("Only an authorized radiologist may verify or amend final radiology reports.")
        if target == "acquired" and principal.role not in {"radiologist", "lab_tech", "nurse", "super_admin"}:
            raise AuthorizationError("Role lacks authorization to record imaging examination acquisition.")
        if target == "preliminary" and principal.role not in {"radiologist", "doctor", "super_admin"}:
            raise AuthorizationError("Role lacks authorization to enter preliminary radiology report.")

        if examination_technique:
            order.examination_technique = examination_technique
        self._record_order_transition(
            order,
            principal,
            target_status=target,
            assigned_radiologist_id=assigned_radiologist_id,
            assigned_technician_id=assigned_technician_id,
            notes=notes,
        )
        if target == "acquired":
            # Mark any active schedule completed
            sched = self.session.scalar(
                select(RadiologySchedule).where(
                    RadiologySchedule.organization_id == principal.organization_id,
                    RadiologySchedule.imaging_order_id == order.id,
                    RadiologySchedule.scheduling_status.in_(["scheduled", "rescheduled"]),
                )
            )
            if sched is not None:
                sched.scheduling_status = "completed"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action=f"RADIOLOGY_ORDER_{target.upper()}",
            resource_type="ImagingOrder",
            resource_id=order.id,
        )
        return order

    def search_worklist(
        self,
        organization_id: str,
        *,
        q: str | None = None,
        status_filter: str | None = None,
        modality: str | None = None,
        assigned_radiologist_id: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ImagingOrder], int]:
        stmt = select(ImagingOrder).where(ImagingOrder.organization_id == organization_id)
        if q:
            like_q = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    ImagingOrder.order_number.ilike(like_q),
                    ImagingOrder.body_part.ilike(like_q),
                    ImagingOrder.clinical_indication.ilike(like_q),
                )
            )
        if status_filter:
            stmt = stmt.where(ImagingOrder.status == status_filter.lower())
        if modality:
            stmt = stmt.where(ImagingOrder.modality == modality.upper())
        if assigned_radiologist_id:
            stmt = stmt.where(ImagingOrder.assigned_radiologist_id == assigned_radiologist_id)

        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(
            self.session.scalars(
                stmt.order_by(ImagingOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()
        )
        return rows, int(total)

    def _next_report_version(self, organization_id: str, order_id: str) -> int:
        count = (
            self.session.scalar(
                select(func.count())
                .select_from(RadiologyReportVersion)
                .where(
                    RadiologyReportVersion.organization_id == organization_id,
                    RadiologyReportVersion.imaging_order_id == order_id,
                )
            )
            or 0
        )
        return int(count) + 1

    def create_preliminary_report(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: RadiologyPreliminaryReportRequest,
    ) -> RadiologyReportVersion:
        if principal.role not in {"radiologist", "doctor", "super_admin"}:
            raise AuthorizationError("Role not authorized to author preliminary radiology reports.")

        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        if order.status in {"verified", "addendum"}:
            raise ClinicalSafetyError("Verified reports cannot be reverted to preliminary; create an addendum instead.")
        if order.status != "acquired":
            raise ValidationConflictError("Preliminary reporting requires examination status 'acquired'.")

        self._record_order_transition(order, principal, target_status="preliminary", notes="Preliminary report saved")
        order.examination_technique = payload.examination_technique or order.examination_technique
        order.report_findings = payload.findings
        order.impression = payload.impression
        order.recommendations = payload.recommendations

        ver = RadiologyReportVersion(
            organization_id=principal.organization_id,
            imaging_order_id=order.id,
            version_number=self._next_report_version(principal.organization_id, order.id),
            report_stage="preliminary",
            clinical_indication=payload.clinical_indication or order.clinical_indication,
            examination_technique=order.examination_technique,
            findings=payload.findings,
            impression=payload.impression,
            recommendations=payload.recommendations,
            author_user_id=principal.user_id,
        )
        self.session.add(ver)
        self.session.flush()
        self.session.refresh(ver)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_PRELIMINARY_REPORTED",
            resource_type="RadiologyReportVersion",
            resource_id=ver.id,
            details={"order_id": order.id, "version": ver.version_number},
        )
        return ver

    def verify_final_report(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: RadiologyVerifyReportRequest,
    ) -> RadiologyReportVersion:
        if principal.role not in {"radiologist", "super_admin"}:
            raise AuthorizationError("Only an authorized radiologist may verify final radiology reports.")

        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        if order.status in {"verified", "addendum"}:
            raise ClinicalSafetyError("Verified radiology reports are immutable; use the addendum endpoint.")
        if order.status not in {"acquired", "preliminary"}:
            raise ValidationConflictError(
                f"Cannot verify radiology report from '{order.status}' state; acquisition or preliminary report required."
            )

        now = datetime.now(timezone.utc)
        self._record_order_transition(order, principal, target_status="verified", notes="Final radiologist verification")
        order.examination_technique = payload.examination_technique or order.examination_technique
        order.report_findings = payload.findings
        order.impression = payload.impression
        order.recommendations = payload.recommendations
        order.report_verified_by = principal.user_id
        order.verified_at = now
        if not order.assigned_radiologist_id:
            order.assigned_radiologist_id = principal.user_id

        ver = RadiologyReportVersion(
            organization_id=principal.organization_id,
            imaging_order_id=order.id,
            version_number=self._next_report_version(principal.organization_id, order.id),
            report_stage="verified",
            clinical_indication=payload.clinical_indication or order.clinical_indication,
            examination_technique=order.examination_technique,
            findings=payload.findings,
            impression=payload.impression,
            recommendations=payload.recommendations,
            author_user_id=principal.user_id,
            verified_by_user_id=principal.user_id,
            verified_at=now,
        )
        self.session.add(ver)
        self.session.flush()
        self.session.refresh(ver)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_REPORT_VERIFIED",
            resource_type="RadiologyReportVersion",
            resource_id=ver.id,
            details={"order_id": order.id, "version": ver.version_number},
        )
        return ver

    def create_addendum(
        self,
        principal: AuthenticatedPrincipal,
        order_id: str,
        payload: RadiologyAddendumRequest,
    ) -> RadiologyReportVersion:
        if principal.role not in {"radiologist", "super_admin"}:
            raise AuthorizationError("Only an authorized radiologist may create report addenda.")

        order = self.order_repo.get_by_id(order_id, principal.organization_id)
        if order.status not in {"verified", "addendum"}:
            raise ValidationConflictError("Addenda can only be issued after final report verification.")

        now = datetime.now(timezone.utc)
        self._record_order_transition(
            order,
            principal,
            target_status="addendum",
            notes=f"Addendum: {payload.addendum_reason}",
        )
        ver = RadiologyReportVersion(
            organization_id=principal.organization_id,
            imaging_order_id=order.id,
            version_number=self._next_report_version(principal.organization_id, order.id),
            report_stage="addendum",
            clinical_indication=order.clinical_indication,
            examination_technique=order.examination_technique,
            findings=payload.findings,
            impression=payload.impression,
            recommendations=payload.recommendations,
            addendum_reason=payload.addendum_reason,
            author_user_id=principal.user_id,
            verified_by_user_id=principal.user_id,
            verified_at=now,
        )
        self.session.add(ver)
        self.session.flush()
        self.session.refresh(ver)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_REPORT_ADDENDUM",
            resource_type="RadiologyReportVersion",
            resource_id=ver.id,
            details={"order_id": order.id, "version": ver.version_number},
        )
        return ver

    def list_report_history(self, organization_id: str, order_id: str) -> list[RadiologyReportVersion]:
        self.order_repo.get_by_id(order_id, organization_id)
        return list(
            self.session.scalars(
                select(RadiologyReportVersion)
                .where(
                    RadiologyReportVersion.organization_id == organization_id,
                    RadiologyReportVersion.imaging_order_id == order_id,
                )
                .order_by(RadiologyReportVersion.version_number.asc())
            ).all()
        )

    # ------------------------------------------------------------------
    # PACS & DICOM Metadata Sandbox
    # ------------------------------------------------------------------
    def register_pacs_study(
        self,
        principal: AuthenticatedPrincipal,
        payload: PacsStudyCreate,
    ) -> PacsStudyMetadata:
        validate_dicom_uid(payload.study_instance_uid)
        order = self.order_repo.get_by_id(payload.imaging_order_id, principal.organization_id)
        dup_uid = self.session.scalar(
            select(PacsStudyMetadata).where(
                PacsStudyMetadata.organization_id == principal.organization_id,
                PacsStudyMetadata.study_instance_uid == payload.study_instance_uid,
            )
        )
        if dup_uid is not None:
            raise ValidationConflictError("Duplicate Study Instance UID within organization.")
        dup_acc = self.session.scalar(
            select(PacsStudyMetadata).where(
                PacsStudyMetadata.organization_id == principal.organization_id,
                PacsStudyMetadata.accession_number == payload.accession_number,
            )
        )
        if dup_acc is not None:
            raise ValidationConflictError("Duplicate accession number within organization.")

        study = PacsStudyMetadata(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            imaging_order_id=order.id,
            study_instance_uid=payload.study_instance_uid,
            accession_number=payload.accession_number,
            modality_type=order.modality,
            study_description=payload.study_description,
            study_datetime=payload.study_datetime or datetime.now(timezone.utc),
            referring_clinician_id=order.ordered_by_user_id,
            performing_department_id=payload.performing_department_id,
            pacs_ae_title=payload.pacs_ae_title,
            pacs_endpoint_url=payload.pacs_endpoint_url,
            integration_status="sandbox_registered",
            external_study_ref=payload.external_study_ref,
        )
        created = self.study_repo.create(study)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PACS_STUDY_REGISTERED",
            resource_type="PacsStudyMetadata",
            resource_id=created.id,
            details={"accession_number": payload.accession_number},
        )
        return created

    def register_pacs_series(
        self,
        principal: AuthenticatedPrincipal,
        study_id: str,
        payload: PacsSeriesCreate,
    ) -> PacsSeriesMetadata:
        validate_dicom_uid(payload.series_instance_uid)
        study = self.study_repo.get_by_id(study_id, principal.organization_id)
        dup = self.session.scalar(
            select(PacsSeriesMetadata).where(
                PacsSeriesMetadata.organization_id == principal.organization_id,
                PacsSeriesMetadata.series_instance_uid == payload.series_instance_uid,
            )
        )
        if dup is not None:
            raise ValidationConflictError("Duplicate Series Instance UID within organization.")

        series = PacsSeriesMetadata(
            organization_id=principal.organization_id,
            study_id=study.id,
            series_instance_uid=payload.series_instance_uid,
            series_number=payload.series_number,
            modality_type=payload.modality_type,
            series_description=payload.series_description,
            body_part_examined=payload.body_part_examined,
        )
        return self.series_repo.create(series)

    def register_pacs_instance(
        self,
        principal: AuthenticatedPrincipal,
        series_id: str,
        payload: PacsInstanceCreate,
    ) -> PacsInstanceMetadata:
        validate_dicom_uid(payload.sop_instance_uid)
        validate_dicom_uid(payload.sop_class_uid)
        series = self.series_repo.get_by_id(series_id, principal.organization_id)
        dup = self.session.scalar(
            select(PacsInstanceMetadata).where(
                PacsInstanceMetadata.organization_id == principal.organization_id,
                PacsInstanceMetadata.sop_instance_uid == payload.sop_instance_uid,
            )
        )
        if dup is not None:
            raise ValidationConflictError("Duplicate SOP Instance UID within organization.")

        inst = PacsInstanceMetadata(
            organization_id=principal.organization_id,
            series_id=series.id,
            sop_instance_uid=payload.sop_instance_uid,
            sop_class_uid=payload.sop_class_uid,
            instance_number=payload.instance_number,
            external_object_uri=payload.external_object_uri,
        )
        self.session.add(inst)
        self.session.flush()
        self.session.refresh(inst)
        return inst

    def get_pacs_study_bundle(self, organization_id: str, order_id: str) -> dict:
        self.order_repo.get_by_id(order_id, organization_id)
        studies = list(
            self.session.scalars(
                select(PacsStudyMetadata).where(
                    PacsStudyMetadata.organization_id == organization_id,
                    PacsStudyMetadata.imaging_order_id == order_id,
                )
            ).all()
        )
        bundle_studies = []
        for st in studies:
            series_rows = list(
                self.session.scalars(
                    select(PacsSeriesMetadata)
                    .where(
                        PacsSeriesMetadata.organization_id == organization_id,
                        PacsSeriesMetadata.study_id == st.id,
                    )
                    .order_by(PacsSeriesMetadata.series_number.asc())
                ).all()
            )
            series_items = []
            for sr in series_rows:
                inst_rows = list(
                    self.session.scalars(
                        select(PacsInstanceMetadata)
                        .where(
                            PacsInstanceMetadata.organization_id == organization_id,
                            PacsInstanceMetadata.series_id == sr.id,
                        )
                        .order_by(PacsInstanceMetadata.instance_number.asc())
                    ).all()
                )
                series_items.append(
                    {
                        "id": sr.id,
                        "series_instance_uid": sr.series_instance_uid,
                        "series_number": sr.series_number,
                        "modality_type": sr.modality_type,
                        "series_description": sr.series_description,
                        "instances": [
                            {
                                "id": inst.id,
                                "sop_instance_uid": inst.sop_instance_uid,
                                "sop_class_uid": inst.sop_class_uid,
                                "instance_number": inst.instance_number,
                            }
                            for inst in inst_rows
                        ],
                    }
                )
            bundle_studies.append(
                {
                    "id": st.id,
                    "study_instance_uid": st.study_instance_uid,
                    "accession_number": st.accession_number,
                    "modality_type": st.modality_type,
                    "study_description": st.study_description,
                    "pacs_ae_title": st.pacs_ae_title,
                    "integration_status": st.integration_status,
                    "series": series_items,
                }
            )
        return {
            "imaging_order_id": order_id,
            "pacs_mode": "sandbox_metadata_adapter",
            "studies": bundle_studies,
        }

    # ------------------------------------------------------------------
    # Critical Imaging Findings & Clinician Acknowledgment
    # ------------------------------------------------------------------
    def create_critical_finding(
        self,
        principal: AuthenticatedPrincipal,
        payload: CriticalFindingCreate,
    ) -> CriticalImagingFinding:
        if principal.role not in {"radiologist", "doctor", "super_admin"}:
            raise AuthorizationError("Role not authorized to raise critical imaging findings.")

        order = self.order_repo.get_by_id(payload.imaging_order_id, principal.organization_id)
        self.user_repo.get_by_id(payload.intended_clinician_id, principal.organization_id)

        now = datetime.now(timezone.utc)
        finding = CriticalImagingFinding(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            imaging_order_id=order.id,
            finding_classification=payload.finding_classification,
            criticality_reason=payload.criticality_reason,
            reporting_radiologist_id=principal.user_id,
            intended_clinician_id=payload.intended_clinician_id,
            notification_status="dispatched",
            escalation_status="escalated",
            acknowledgment_status="pending",
            escalated_at=now,
            escalation_history=[
                {
                    "event": "initial_escalation",
                    "actor_id": principal.user_id,
                    "intended_clinician_id": payload.intended_clinician_id,
                    "at": now.isoformat(),
                }
            ],
        )
        created = self.finding_repo.create(finding)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_CRITICAL_FINDING_ESCALATED",
            resource_type="CriticalImagingFinding",
            resource_id=created.id,
            details={"order_id": order.id, "classification": payload.finding_classification},
        )
        return created

    def list_critical_findings(
        self,
        organization_id: str,
        *,
        acknowledgment_status: str | None = None,
    ) -> list[CriticalImagingFinding]:
        stmt = select(CriticalImagingFinding).where(CriticalImagingFinding.organization_id == organization_id)
        if acknowledgment_status:
            stmt = stmt.where(CriticalImagingFinding.acknowledgment_status == acknowledgment_status)
        return list(self.session.scalars(stmt.order_by(CriticalImagingFinding.escalated_at.desc())).all())

    def acknowledge_critical_finding(
        self,
        principal: AuthenticatedPrincipal,
        finding_id: str,
        *,
        notes: str | None = None,
    ) -> CriticalImagingFinding:
        if principal.role not in {"doctor", "emergency_clinician", "super_admin"}:
            raise AuthorizationError("Only an authorized clinician may acknowledge critical imaging findings.")

        finding = self.finding_repo.get_by_id(finding_id, principal.organization_id)
        if finding.acknowledgment_status == "acknowledged":
            raise ValidationConflictError("Critical imaging finding has already been acknowledged.")

        now = datetime.now(timezone.utc)
        finding.acknowledgment_status = "acknowledged"
        finding.escalation_status = "acknowledged"
        finding.acknowledged_by_user_id = principal.user_id
        finding.acknowledged_at = now
        finding.acknowledgment_notes = notes
        finding.escalation_history = [
            *list(finding.escalation_history or []),
            {
                "event": "clinician_acknowledged",
                "actor_id": principal.user_id,
                "at": now.isoformat(),
                "notes": notes,
            },
        ]
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="RADIOLOGY_CRITICAL_FINDING_ACKNOWLEDGED",
            resource_type="CriticalImagingFinding",
            resource_id=finding.id,
            details={"order_id": finding.imaging_order_id},
        )
        return finding

    def get_critical_escalation_history(self, organization_id: str, finding_id: str) -> dict:
        finding = self.finding_repo.get_by_id(finding_id, organization_id)
        return {
            "finding_id": finding.id,
            "imaging_order_id": finding.imaging_order_id,
            "acknowledgment_status": finding.acknowledgment_status,
            "escalation_status": finding.escalation_status,
            "escalation_history": finding.escalation_history,
        }

    # ------------------------------------------------------------------
    # Operational Analytics
    # ------------------------------------------------------------------
    def get_radiology_analytics(self, organization_id: str) -> dict:
        orders = list(
            self.session.scalars(select(ImagingOrder).where(ImagingOrder.organization_id == organization_id)).all()
        )
        modalities = {
            m.id: m.modality_code
            for m in self.session.scalars(
                select(RadiologyModality).where(
                    RadiologyModality.organization_id == organization_id,
                    RadiologyModality.is_deleted.is_(False),
                )
            ).all()
        }
        schedules = list(
            self.session.scalars(select(RadiologySchedule).where(RadiologySchedule.organization_id == organization_id)).all()
        )
        findings = list(
            self.session.scalars(
                select(CriticalImagingFinding).where(CriticalImagingFinding.organization_id == organization_id)
            ).all()
        )

        status_breakdown: dict[str, int] = {}
        tat_minutes: list[float] = []
        for o in orders:
            st = o.status.lower()
            status_breakdown[st] = status_breakdown.get(st, 0) + 1
            if o.verified_at is not None and o.created_at is not None:
                delta = (_as_utc(o.verified_at) - _as_utc(o.created_at)).total_seconds() / 60.0
                tat_minutes.append(max(0.0, round(delta, 2)))

        utilization: dict[str, dict] = {}
        for code in modalities.values():
            utilization[code] = {"scheduled_sessions": 0, "booked_minutes": 0.0}
        cancelled_count = 0
        rescheduled_count = 0
        for s in schedules:
            if s.scheduling_status == "cancelled":
                cancelled_count += 1
            else:
                code = modalities.get(s.modality_id, s.modality_id)
                entry = utilization.setdefault(code, {"scheduled_sessions": 0, "booked_minutes": 0.0})
                entry["scheduled_sessions"] += 1
                entry["booked_minutes"] = round(
                    entry["booked_minutes"] + max(0.0, (_as_utc(s.end_time) - _as_utc(s.start_time)).total_seconds() / 60.0),
                    2,
                )
            if s.reschedule_count > 0:
                rescheduled_count += 1

        acked = sum(1 for f in findings if f.acknowledgment_status == "acknowledged")
        return {
            "total_orders": len(orders),
            "status_breakdown": status_breakdown,
            "pending_examinations": sum(status_breakdown.get(k, 0) for k in ("ordered", "scheduled")),
            "pending_verification_count": sum(status_breakdown.get(k, 0) for k in ("acquired", "preliminary")),
            "average_turnaround_minutes": round(statistics.mean(tat_minutes), 2) if tat_minutes else None,
            "modality_utilization": utilization,
            "critical_findings_total": len(findings),
            "critical_findings_pending": len(findings) - acked,
            "critical_acknowledgment_rate_pct": round((acked / len(findings)) * 100.0, 2) if findings else 0.0,
            "total_schedules": len(schedules),
            "cancelled_schedules_count": cancelled_count,
            "rescheduled_schedules_count": rescheduled_count,
        }
