"""Patient registration, deduplication, search, contact, consent, and export service."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import (
    AuthorizationError,
    ResourceNotFoundError,
    ValidationConflictError,
)
from backend.app.core.pagination import PageParams, PaginatedResponse, build_page_meta
from backend.app.core.security import AuthenticatedPrincipal, has_permission
from backend.app.models.patient import Patient, PatientConsent, PatientEmergencyContact
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.patient import (
    DuplicateCandidate,
    DuplicateCheckRequest,
    EmergencyContactCreate,
    PatientConsentCreate,
    PatientConsentSummaryResponse,
    PatientCreate,
    PatientDetailResponse,
    PatientExportBundle,
    PatientResponse,
    PatientUpdate,
    ScoredDuplicateCandidate,
)
from backend.app.services.audit_service import AuditService


class PatientService:
    """Business logic for patient lifecycle, deduplication, and authorized access."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def _generate_mrn(self, organization_id: str) -> str:
        prefix = organization_id.replace("-", "")[:4].upper()
        suffix = uuid.uuid4().hex[:8].upper()
        return f"MRN-{prefix}-{suffix}"

    def find_duplicates(
        self,
        organization_id: str,
        payload: DuplicateCheckRequest,
    ) -> list[DuplicateCandidate]:
        stmt = select(Patient).where(
            Patient.organization_id == organization_id,
            Patient.is_deleted.is_(False),
        )
        candidates = self.session.scalars(stmt).all()
        matches: list[DuplicateCandidate] = []
        fn = payload.first_name.strip().lower()
        ln = payload.last_name.strip().lower()
        for pat in candidates:
            reasons: list[str] = []
            if (
                pat.first_name.strip().lower() == fn
                and pat.last_name.strip().lower() == ln
                and pat.date_of_birth == payload.date_of_birth
            ):
                reasons.append("exact_name_and_dob")
            if payload.phone and pat.phone.strip() == payload.phone.strip():
                reasons.append("phone_match")
            if payload.email and pat.email and pat.email.lower() == str(payload.email).lower():
                reasons.append("email_match")
            if reasons:
                matches.append(
                    DuplicateCandidate(
                        patient_id=pat.id,
                        mrn=pat.mrn,
                        full_name=f"{pat.first_name} {pat.last_name}",
                        date_of_birth=pat.date_of_birth,
                        phone=pat.phone,
                        match_reason=",".join(reasons),
                    )
                )
        return matches

    def register_patient(
        self,
        principal: AuthenticatedPrincipal,
        payload: PatientCreate,
    ) -> Patient:
        if not payload.allow_duplicate_override:
            dups = self.find_duplicates(
                principal.organization_id,
                DuplicateCheckRequest(
                    first_name=payload.first_name,
                    last_name=payload.last_name,
                    date_of_birth=payload.date_of_birth,
                    phone=payload.phone,
                    email=payload.email,
                ),
            )
            if dups:
                raise ValidationConflictError(
                    "Potential duplicate patient record detected.",
                    details={"candidates": [d.model_dump(mode="json") for d in dups]},
                )

        patient = Patient(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            mrn=self._generate_mrn(principal.organization_id),
            user_id=payload.user_id,
            first_name=payload.first_name.strip(),
            last_name=payload.last_name.strip(),
            date_of_birth=payload.date_of_birth,
            gender=payload.gender,
            blood_group=payload.blood_group,
            phone=payload.phone.strip(),
            email=str(payload.email).lower() if payload.email else None,
            address_line1=payload.address_line1,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
            national_health_id=payload.national_health_id,
            communication_preference=payload.communication_preference,
            preferred_language=payload.preferred_language,
        )
        created = self.repo.create(patient)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PATIENT_REGISTERED",
            resource_type="Patient",
            resource_id=created.id,
            details={"mrn": created.mrn},
        )
        return created

    def search_patients(
        self,
        principal: AuthenticatedPrincipal,
        *,
        q: str | None = None,
        status_filter: str | None = None,
        params: PageParams,
    ) -> PaginatedResponse[PatientResponse]:
        stmt = select(Patient).where(
            Patient.organization_id == principal.organization_id,
            Patient.is_deleted.is_(False),
        )
        if q:
            like_term = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Patient.mrn.ilike(like_term),
                    Patient.first_name.ilike(like_term),
                    Patient.last_name.ilike(like_term),
                    Patient.phone.ilike(like_term),
                    Patient.email.ilike(like_term),
                )
            )
        if status_filter:
            stmt = stmt.where(Patient.status == status_filter)

        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.session.scalars(
            stmt.order_by(Patient.created_at.desc()).offset(params.offset).limit(params.page_size)
        ).all()
        return PaginatedResponse(
            items=[PatientResponse.model_validate(r) for r in rows],
            meta=build_page_meta(page=params.page, page_size=params.page_size, total_items=int(total)),
        )

    def get_authorized_patient(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
    ) -> Patient:
        patient = self.repo.get_by_id(patient_id, principal.organization_id)
        if has_permission(principal, "patient:read"):
            return patient
        if has_permission(principal, "patient:read_self") and patient.user_id == principal.user_id:
            return patient
        raise AuthorizationError("Not authorized to view this patient record.")

    def update_patient(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: PatientUpdate,
    ) -> Patient:
        patient = self.repo.get_by_id(patient_id, principal.organization_id)
        updates = payload.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(patient, key, value)
        patient.updated_by = principal.user_id
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PATIENT_UPDATED",
            resource_type="Patient",
            resource_id=patient.id,
            details={"fields": sorted(updates.keys())},
        )
        return patient

    def add_emergency_contact(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: EmergencyContactCreate,
    ) -> PatientEmergencyContact:
        patient = self.repo.get_by_id(patient_id, principal.organization_id)
        contact = PatientEmergencyContact(
            organization_id=principal.organization_id,
            patient_id=patient.id,
            full_name=payload.full_name.strip(),
            relationship_type=payload.relationship_type.strip(),
            phone=payload.phone.strip(),
            email=str(payload.email).lower() if payload.email else None,
            is_primary=payload.is_primary,
        )
        self.session.add(contact)
        self.session.flush()
        self.session.refresh(contact)
        return contact

    def record_consent(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: PatientConsentCreate,
    ) -> PatientConsent:
        patient = self.get_authorized_patient(principal, patient_id)
        now = datetime.now(timezone.utc)
        consent = PatientConsent(
            organization_id=principal.organization_id,
            patient_id=patient.id,
            consent_type=payload.consent_type,
            scope=payload.scope,
            granted=payload.granted,
            granted_at=now,
            expires_at=payload.expires_at,
            revoked_at=None if payload.granted else now,
            recorded_by=principal.user_id,
            notes=payload.notes,
        )
        self.session.add(consent)
        self.session.flush()
        self.session.refresh(consent)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PATIENT_CONSENT_RECORDED",
            resource_type="PatientConsent",
            resource_id=consent.id,
            details={"patient_id": patient.id, "consent_type": consent.consent_type, "granted": consent.granted},
        )
        return consent

    def export_patient_data(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
    ) -> PatientExportBundle:
        patient = self.get_authorized_patient(principal, patient_id)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PATIENT_DATA_EXPORTED",
            resource_type="Patient",
            resource_id=patient.id,
        )
        return PatientExportBundle(
            exported_at=datetime.now(timezone.utc),
            organization_id=principal.organization_id,
            exported_by=principal.user_id,
            patient=PatientDetailResponse.model_validate(patient),
        )

    def score_duplicates(
        self,
        organization_id: str,
        payload: DuplicateCheckRequest,
        *,
        min_score: float = 0.45,
    ) -> list[ScoredDuplicateCandidate]:
        """Score potential duplicate patients using weighted fuzzy name, DOB, phone, and email signals."""
        candidates = self.session.scalars(
            select(Patient).where(
                Patient.organization_id == organization_id,
                Patient.is_deleted.is_(False),
            )
        ).all()

        target_name = f"{payload.first_name.strip()} {payload.last_name.strip()}".lower()
        scored: list[ScoredDuplicateCandidate] = []
        for pat in candidates:
            full_name = f"{pat.first_name.strip()} {pat.last_name.strip()}"
            name_ratio = SequenceMatcher(None, target_name, full_name.lower()).ratio()
            score = 0.0
            reasons: list[str] = []

            if name_ratio >= 0.78:
                score += 0.4 * name_ratio
                reasons.append(f"name_similarity:{name_ratio:.2f}")
            if pat.date_of_birth == payload.date_of_birth:
                score += 0.3
                reasons.append("dob_match")
            if payload.phone and pat.phone.strip() == payload.phone.strip():
                score += 0.25
                reasons.append("phone_match")
            if payload.email and pat.email and pat.email.lower() == str(payload.email).lower():
                score += 0.2
                reasons.append("email_match")

            score = round(min(1.0, score), 3)
            if score >= min_score and reasons:
                risk = "high" if score >= 0.75 else ("moderate" if score >= 0.55 else "low")
                scored.append(
                    ScoredDuplicateCandidate(
                        patient_id=pat.id,
                        mrn=pat.mrn,
                        full_name=full_name,
                        date_of_birth=pat.date_of_birth,
                        phone=pat.phone,
                        match_reason=",".join(reasons),
                        confidence_score=score,
                        risk_level=risk,
                    )
                )

        scored.sort(key=lambda c: c.confidence_score, reverse=True)
        return scored

    def get_consent_summary(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        *,
        within_days: int = 30,
    ) -> PatientConsentSummaryResponse:
        patient = self.get_authorized_patient(principal, patient_id)
        consents = list(
            self.session.scalars(
                select(PatientConsent).where(
                    PatientConsent.organization_id == principal.organization_id,
                    PatientConsent.patient_id == patient.id,
                )
            ).all()
        )
        now = datetime.now(timezone.utc)
        soon_cutoff = now + timedelta(days=within_days)

        active_types: set[str] = set()
        active_count = 0
        revoked_count = 0
        expired_count = 0
        expiring_soon_count = 0

        for c in consents:
            exp = c.expires_at
            if exp is not None and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if not c.granted or c.revoked_at is not None:
                revoked_count += 1
            elif exp is not None and exp <= now:
                expired_count += 1
            else:
                active_count += 1
                active_types.add(c.consent_type)
                if exp is not None and exp <= soon_cutoff:
                    expiring_soon_count += 1

        return PatientConsentSummaryResponse(
            patient_id=patient.id,
            total_records=len(consents),
            active_count=active_count,
            revoked_count=revoked_count,
            expired_count=expired_count,
            expiring_soon_count=expiring_soon_count,
            active_consent_types=sorted(active_types),
        )
