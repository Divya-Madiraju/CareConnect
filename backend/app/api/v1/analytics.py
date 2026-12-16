"""Live SQL-backed operational and financial analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.appointment import Appointment
from backend.app.models.billing import Invoice
from backend.app.models.critical_care import IcuStay
from backend.app.models.enterprise import ImagingOrder
from backend.app.models.lab_pharmacy import LabOrder
from backend.app.models.operations import Admission, Bed, EmergencyEncounter
from backend.app.models.patient import Patient
from backend.app.models.prescription import Prescription

router = APIRouter(prefix="/analytics", tags=["operational-analytics"])


@router.get("/operational")
def operational_dashboard_metrics(
    principal: AuthenticatedPrincipal = Depends(require_permissions("analytics:read")),
    db: Session = Depends(get_db),
) -> dict:
    org_id = principal.organization_id

    total_patients = db.scalar(
        select(func.count()).select_from(Patient).where(Patient.organization_id == org_id, Patient.is_deleted.is_(False))
    ) or 0
    total_appointments = db.scalar(
        select(func.count()).select_from(Appointment).where(Appointment.organization_id == org_id, Appointment.is_deleted.is_(False))
    ) or 0
    completed_appointments = db.scalar(
        select(func.count()).select_from(Appointment).where(
            Appointment.organization_id == org_id, Appointment.is_deleted.is_(False), Appointment.status == "completed"
        )
    ) or 0
    total_beds = db.scalar(
        select(func.count()).select_from(Bed).where(Bed.organization_id == org_id, Bed.is_deleted.is_(False))
    ) or 0
    occupied_beds = db.scalar(
        select(func.count()).select_from(Bed).where(
            Bed.organization_id == org_id, Bed.is_deleted.is_(False), Bed.status == "occupied"
        )
    ) or 0
    active_admissions = db.scalar(
        select(func.count()).select_from(Admission).where(
            Admission.organization_id == org_id, Admission.is_deleted.is_(False), Admission.status == "admitted"
        )
    ) or 0
    pending_lab_orders = db.scalar(
        select(func.count()).select_from(LabOrder).where(
            LabOrder.organization_id == org_id, LabOrder.status.in_(["ordered", "sample_collected", "draft_result"])
        )
    ) or 0
    total_revenue_billed = db.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.organization_id == org_id, Invoice.is_deleted.is_(False)
        )
    ) or 0

    occupancy_pct = round((occupied_beds / total_beds) * 100.0, 2) if total_beds > 0 else 0.0
    completion_rate = round((completed_appointments / total_appointments) * 100.0, 2) if total_appointments > 0 else 0.0

    return {
        "organization_id": org_id,
        "total_patients": int(total_patients),
        "total_appointments": int(total_appointments),
        "appointment_completion_rate_percent": completion_rate,
        "total_beds": int(total_beds),
        "occupied_beds": int(occupied_beds),
        "bed_occupancy_percent": occupancy_pct,
        "active_admissions": int(active_admissions),
        "pending_lab_orders": int(pending_lab_orders),
        "total_revenue_billed": round(float(total_revenue_billed), 2),
    }


@router.get("/executive-scorecard")
def executive_kpi_scorecard(
    principal: AuthenticatedPrincipal = Depends(require_permissions("analytics:read")),
    db: Session = Depends(get_db),
) -> dict:
    """Live SQL executive KPI scorecard spanning clinical, diagnostic, critical care, and revenue throughput."""
    org_id = principal.organization_id
    op = operational_dashboard_metrics(principal=principal, db=db)

    total_collected = float(
        db.scalar(
            select(func.coalesce(func.sum(Invoice.paid_amount), 0)).where(
                Invoice.organization_id == org_id, Invoice.is_deleted.is_(False)
            )
        )
        or 0.0
    )
    active_icu = int(
        db.scalar(
            select(func.count()).select_from(IcuStay).where(
                IcuStay.organization_id == org_id, IcuStay.is_deleted.is_(False), IcuStay.status == "active"
            )
        )
        or 0
    )
    active_ed = int(
        db.scalar(
            select(func.count()).select_from(EmergencyEncounter).where(
                EmergencyEncounter.organization_id == org_id, EmergencyEncounter.disposition.is_(None)
            )
        )
        or 0
    )
    verified_imaging = int(
        db.scalar(
            select(func.count()).select_from(ImagingOrder).where(
                ImagingOrder.organization_id == org_id, ImagingOrder.status.in_(["verified", "addendum"])
            )
        )
        or 0
    )
    total_rx = int(
        db.scalar(
            select(func.count()).select_from(Prescription).where(
                Prescription.organization_id == org_id, Prescription.is_deleted.is_(False)
            )
        )
        or 0
    )
    billed = op["total_revenue_billed"]
    collection_ratio = round((total_collected / billed) * 100.0, 2) if billed > 0 else 0.0
    return {
        **op,
        "total_revenue_collected": round(total_collected, 2),
        "collection_ratio_percent": collection_ratio,
        "active_icu_stays": active_icu,
        "active_ed_encounters": active_ed,
        "verified_imaging_orders": verified_imaging,
        "total_prescriptions": total_rx,
    }
