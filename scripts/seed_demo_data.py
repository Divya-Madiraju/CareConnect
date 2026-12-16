"""Idempotent synthetic demonstration data seeder for CareConnect local development.

WARNING: Generates strictly synthetic demonstration records only. Never use real PHI.
"""

from __future__ import annotations

from datetime import date, time, timedelta

from sqlalchemy import select

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings, get_settings
from backend.app.core.security import hash_password
from backend.app.db.session import DatabaseManager
from backend.app.models.appointment import DoctorProfile, DoctorSchedule
from backend.app.models.auth import User
from backend.app.models.enterprise import BloodUnit
from backend.app.models.lab_pharmacy import LabTestCatalog, MedicineBatch, MedicineInventoryItem
from backend.app.models.operations import Bed, Room, Ward
from backend.app.models.organization import Branch, Department, Hospital, Organization
from backend.app.models.patient import Patient
from backend.app.models.prescription import DrugInteractionReference, MedicationReference
from backend.app.models.radiology_ris import RadiologyModality


def seed_demo_environment(settings: Settings | None = None) -> dict[str, str]:
    """Create tables if needed and populate an idempotent synthetic hospital tenant."""
    cfg = settings or get_settings()
    manager = DatabaseManager(cfg)
    manager.create_all()

    with manager.session_scope() as session:
        org = session.scalar(select(Organization).where(Organization.code == "CARE-DEMO"))
        if org is None:
            org = Organization(
                code="CARE-DEMO",
                name="CareConnect Synthetic Teaching Hospital",
                org_type="multi_specialty_hospital",
                country_code="IN",
            )
            session.add(org)
            session.flush()

        hosp = session.scalar(
            select(Hospital).where(Hospital.organization_id == org.id, Hospital.code == "HOSP-MAIN")
        )
        if hosp is None:
            hosp = Hospital(
                organization_id=org.id,
                organization_ref_id=org.id,
                code="HOSP-MAIN",
                name="CareConnect Central Campus",
                city="Hyderabad",
                state="Telangana",
                bed_capacity=250,
            )
            session.add(hosp)
            session.flush()

        branch = session.scalar(
            select(Branch).where(Branch.organization_id == org.id, Branch.code == "BR-01")
        )
        if branch is None:
            branch = Branch(
                organization_id=org.id,
                hospital_id=hosp.id,
                code="BR-01",
                name="Main Medical Campus",
                is_emergency_enabled=True,
            )
            session.add(branch)
            session.flush()

        dept = session.scalar(
            select(Department).where(Department.branch_id == branch.id, Department.code == "GENMED")
        )
        if dept is None:
            dept = Department(
                organization_id=org.id,
                branch_id=branch.id,
                code="GENMED",
                name="General Medicine",
                department_type="clinical",
            )
            session.add(dept)
            session.flush()

        demo_users = [
            ("admin@demo.careconnect.org", "Demo Hospital Admin", "hospital_admin"),
            ("doctor@demo.careconnect.org", "Dr. Ananya Rao (Synthetic)", "doctor"),
            ("nurse@demo.careconnect.org", "Nurse Kavita Nair (Synthetic)", "nurse"),
            ("lab@demo.careconnect.org", "Lab Tech Rohan Das (Synthetic)", "lab_tech"),
            ("radiologist@demo.careconnect.org", "Dr. Vikram Joshi (Radiologist)", "radiologist"),
            ("pharmacy@demo.careconnect.org", "Pharmacist Meera Iyer (Synthetic)", "pharmacist"),
            ("billing@demo.careconnect.org", "Billing Coordinator (Synthetic)", "billing_staff"),
        ]
        user_map: dict[str, User] = {}
        for email, full_name, role in demo_users:
            u = session.scalar(
                select(User).where(User.organization_id == org.id, User.email == email)
            )
            if u is None:
                u = User(
                    organization_id=org.id,
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password("DemoPass123!"),
                    role=role,
                    branch_id=branch.id,
                    department_id=dept.id,
                )
                session.add(u)
                session.flush()
            user_map[role] = u

        doc_user = user_map["doctor"]
        doc_profile = session.scalar(
            select(DoctorProfile).where(
                DoctorProfile.organization_id == org.id,
                DoctorProfile.license_number == "DEMO-MCI-001",
            )
        )
        if doc_profile is None:
            doc_profile = DoctorProfile(
                organization_id=org.id,
                user_id=doc_user.id,
                department_id=dept.id,
                branch_id=branch.id,
                full_name=doc_user.full_name,
                license_number="DEMO-MCI-001",
                specialization="Internal Medicine",
                qualifications="MBBS, MD",
                consultation_duration_minutes=20,
                consultation_fee=500.0,
            )
            session.add(doc_profile)
            session.flush()
            for dow in range(0, 5):
                session.add(
                    DoctorSchedule(
                        organization_id=org.id,
                        doctor_id=doc_profile.id,
                        day_of_week=dow,
                        start_time=time(9, 0),
                        end_time=time(13, 0),
                        slot_duration_minutes=20,
                    )
                )

        if session.scalar(select(Patient).where(Patient.organization_id == org.id)) is None:
            session.add(
                Patient(
                    organization_id=org.id,
                    mrn="MRN-DEMO-0001",
                    first_name="Synthetic",
                    last_name="PatientOne",
                    date_of_birth=date(1988, 5, 14),
                    gender="female",
                    blood_group="O+",
                    phone="+919000000001",
                    email="patient1@demo.careconnect.org",
                )
            )

        if session.scalar(select(Ward).where(Ward.organization_id == org.id)) is None:
            ward = Ward(
                organization_id=org.id,
                branch_id=branch.id,
                department_id=dept.id,
                code="WARD-A",
                name="General Medical Ward A",
                ward_type="general",
            )
            session.add(ward)
            session.flush()
            room = Room(organization_id=org.id, ward_id=ward.id, room_number="101")
            session.add(room)
            session.flush()
            for idx in range(1, 5):
                session.add(
                    Bed(
                        organization_id=org.id,
                        ward_id=ward.id,
                        room_id=room.id,
                        bed_number=f"A-{idx:02d}",
                    )
                )

        if session.scalar(select(LabTestCatalog).where(LabTestCatalog.organization_id == org.id)) is None:
            session.add(
                LabTestCatalog(
                    organization_id=org.id,
                    test_code="CBC",
                    name="Complete Blood Count",
                    category="Hematology",
                    unit="10^9/L",
                    ref_low=4.0,
                    ref_high=11.0,
                    critical_low=1.5,
                    critical_high=30.0,
                    price=350.0,
                )
            )

        if session.scalar(select(MedicationReference).where(MedicationReference.organization_id == org.id)) is None:
            session.add(
                MedicationReference(
                    organization_id=org.id,
                    generic_name="acetaminophen",
                    drug_class="analgesic",
                    min_daily_dose_mg=500.0,
                    max_daily_dose_mg=4000.0,
                )
            )
            session.add(
                DrugInteractionReference(
                    organization_id=org.id,
                    drug_a_generic="warfarin",
                    drug_b_generic="aspirin",
                    severity="major",
                    clinical_effect="Increased bleeding risk",
                    management_guidance="Monitor INR closely or consider alternative therapy",
                )
            )

        if session.scalar(select(MedicineInventoryItem).where(MedicineInventoryItem.organization_id == org.id)) is None:
            med = MedicineInventoryItem(
                organization_id=org.id,
                sku="PAR-500-DEMO",
                brand_name="Dolo 500 Synthetic",
                generic_name="acetaminophen",
                form="tablet",
                reorder_level=30,
                unit_price=2.5,
            )
            session.add(med)
            session.flush()
            session.add(
                MedicineBatch(
                    organization_id=org.id,
                    medicine_id=med.id,
                    batch_number="DEMO-B01",
                    supplier_name="CareSupply Synthetic",
                    expiry_date=date.today() + timedelta(days=180),
                    quantity_available=120,
                    unit_cost=1.2,
                )
            )

        if session.scalar(select(RadiologyModality).where(RadiologyModality.organization_id == org.id)) is None:
            session.add(
                RadiologyModality(
                    organization_id=org.id,
                    modality_code="CT-DEMO-01",
                    name="64-Slice Synthetic CT",
                    modality_type="CT",
                    department_id=dept.id,
                    location="Imaging Wing L1",
                    operational_status="active",
                    is_available=True,
                )
            )

        if session.scalar(select(BloodUnit).where(BloodUnit.organization_id == org.id)) is None:
            for unit_code, bg in (("BU-DEMO-ON", "O-"), ("BU-DEMO-AP", "A+")):
                session.add(
                    BloodUnit(
                        organization_id=org.id,
                        unit_code=unit_code,
                        blood_group=bg,
                        component_type="packed_rbc",
                        collected_on=date.today() - timedelta(days=3),
                        expires_on=date.today() + timedelta(days=35),
                        storage_location="Fridge-A1",
                        status="available",
                    )
                )

    return {
        "organization_id": org.id,
        "organization_code": org.code,
        "demo_modules": "core,pharmacy_fefo,ris_modality,blood_bank",
    }


if __name__ == "__main__":
    summary = seed_demo_environment()
    print(f"Seeded CareConnect synthetic demo tenant: {summary}")
