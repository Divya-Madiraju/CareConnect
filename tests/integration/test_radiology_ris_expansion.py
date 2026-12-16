"""Comprehensive tests for Phase 13 RIS: modalities, concurrent scheduling, state machine, PACS, reporting, critical findings, and analytics."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app
from backend.app.services.radiology_ris_service import validate_dicom_uid


def _reg_login(client: TestClient, org_id: str, email: str, role: str) -> tuple[str, dict[str, str]]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "organization_id": org_id,
            "email": email,
            "full_name": f"User {role}",
            "password": "Password123!",
            "role": role,
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org_id, "email": email, "password": "Password123!"},
    )
    assert tok.status_code == 200
    return reg.json()["id"], {"Authorization": f"Bearer {tok.json()['access_token']}"}


def test_dicom_uid_validation_rules() -> None:
    import pytest
    from backend.app.core.exceptions import ClinicalSafetyError

    validate_dicom_uid("1.2.840.10008.5.1.4.1.1.2")
    validate_dicom_uid("2.25.123456789012345")

    for bad_uid in ("not-a-uid", "1.2.01.4", "1", "1.2." + ("9" * 70)):
        with pytest.raises(ClinicalSafetyError):
            validate_dicom_uid(bad_uid)


def test_ris_modality_scheduling_state_machine_pacs_reporting_critical_findings_and_analytics() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=1000)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org1 = client.post("/api/v1/organizations", json={"code": "RIS-1", "name": "CareConnect Imaging"}).json()
    org2 = client.post("/api/v1/organizations", json={"code": "RIS-2", "name": "Other Hospital Imaging"}).json()

    admin_id, admin_h = _reg_login(client, org1["id"], "admin@ris1.org", "hospital_admin")
    rad_id, rad_h = _reg_login(client, org1["id"], "rad@ris1.org", "radiologist")
    doc_id, doc_h = _reg_login(client, org1["id"], "doc@ris1.org", "doctor")
    tech_id, tech_h = _reg_login(client, org1["id"], "tech@ris1.org", "lab_tech")
    _, pat_h = _reg_login(client, org1["id"], "pat@ris1.org", "patient")
    _, rad2_h = _reg_login(client, org2["id"], "rad@ris2.org", "radiologist")

    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Rohan", "last_name": "Mehta", "date_of_birth": "1979-08-14", "gender": "male", "phone": "+919811223344"},
    ).json()

    # 1. Modality registration, isolation & maintenance blocking
    assert client.post(
        "/api/v1/enterprise/radiology/modalities",
        headers=doc_h,
        json={"modality_code": "CT-DENIED", "name": "Blocked", "modality_type": "CT", "location": "B1"},
    ).status_code == 403

    ct_mod = client.post(
        "/api/v1/enterprise/radiology/modalities",
        headers=rad_h,
        json={"modality_code": "CT-01", "name": "Siemens 128-Slice CT", "modality_type": "CT", "location": "Basement B2", "ae_title": "CT_01_AE"},
    )
    assert ct_mod.status_code == 201
    ct_mod_id = ct_mod.json()["id"]

    # Tenant isolation on modalities
    assert client.get("/api/v1/enterprise/radiology/modalities", headers=rad2_h).json() == []
    assert client.get("/api/v1/enterprise/radiology/modalities", headers=pat_h).status_code == 403

    # Create 2 CT orders
    order1 = client.post(
        "/api/v1/enterprise/radiology/orders",
        headers=doc_h,
        json={"patient_id": patient["id"], "modality": "CT", "body_part": "Chest", "clinical_indication": "Rule out PE"},
    ).json()
    order2 = client.post(
        "/api/v1/enterprise/radiology/orders",
        headers=doc_h,
        json={"patient_id": patient["id"], "modality": "CT", "body_part": "Head", "clinical_indication": "Sudden headache"},
    ).json()

    # Put modality into maintenance -> booking must fail (409)
    maint = client.patch(
        f"/api/v1/enterprise/radiology/modalities/{ct_mod_id}/status",
        headers=admin_h,
        json={"operational_status": "active", "maintenance_status": "in_maintenance"},
    )
    assert maint.status_code == 200
    assert maint.json()["is_available"] is False

    slot_start = datetime(2027, 4, 15, 9, 0, tzinfo=timezone.utc)
    slot_end = datetime(2027, 4, 15, 9, 30, tzinfo=timezone.utc)
    assert (
        client.post(
            "/api/v1/enterprise/radiology/schedules",
            headers=rad_h,
            json={
                "imaging_order_id": order1["id"],
                "modality_id": ct_mod_id,
                "start_time": slot_start.isoformat(),
                "end_time": slot_end.isoformat(),
            },
        ).status_code
        == 409
    )

    # Restore modality active & available -> booking succeeds
    assert (
        client.patch(
            f"/api/v1/enterprise/radiology/modalities/{ct_mod_id}/status",
            headers=admin_h,
            json={"operational_status": "active", "is_available": True, "maintenance_status": "none"},
        ).status_code
        == 200
    )

    sched1 = client.post(
        "/api/v1/enterprise/radiology/schedules",
        headers=rad_h,
        json={
            "imaging_order_id": order1["id"],
            "modality_id": ct_mod_id,
            "start_time": slot_start.isoformat(),
            "end_time": slot_end.isoformat(),
            "assigned_technician_id": tech_id,
            "assigned_radiologist_id": rad_id,
        },
    )
    assert sched1.status_code == 201
    sched1_id = sched1.json()["id"]

    # Check conflict endpoint & overlapping booking rejection
    conflict_probe = client.get(
        f"/api/v1/enterprise/radiology/schedules/conflicts?modality_id={ct_mod_id}&start_time={(slot_start + timedelta(minutes=10)).isoformat().replace('+', '%2B')}&end_time={(slot_end + timedelta(minutes=10)).isoformat().replace('+', '%2B')}",
        headers=rad_h,
    )
    assert conflict_probe.status_code == 200
    assert conflict_probe.json()["has_conflict"] is True

    assert (
        client.post(
            "/api/v1/enterprise/radiology/schedules",
            headers=rad_h,
            json={
                "imaging_order_id": order2["id"],
                "modality_id": ct_mod_id,
                "start_time": (slot_start + timedelta(minutes=15)).isoformat(),
                "end_time": (slot_end + timedelta(minutes=15)).isoformat(),
            },
        ).status_code
        == 409
    )

    # Availability endpoint shows booked slot
    avail = client.get(
        f"/api/v1/enterprise/radiology/modalities/{ct_mod_id}/availability?target_date=2027-04-15",
        headers=rad_h,
    )
    assert avail.status_code == 200
    assert len(avail.json()["booked_windows"]) == 1

    # Reschedule & Cancel workflow on order2
    sched2 = client.post(
        "/api/v1/enterprise/radiology/schedules",
        headers=rad_h,
        json={
            "imaging_order_id": order2["id"],
            "modality_id": ct_mod_id,
            "start_time": (slot_start + timedelta(hours=1)).isoformat(),
            "end_time": (slot_end + timedelta(hours=1)).isoformat(),
        },
    ).json()
    resched = client.post(
        f"/api/v1/enterprise/radiology/schedules/{sched2['id']}/reschedule",
        headers=rad_h,
        json={
            "start_time": (slot_start + timedelta(hours=2)).isoformat(),
            "end_time": (slot_end + timedelta(hours=2)).isoformat(),
        },
    )
    assert resched.status_code == 200
    assert resched.json()["reschedule_count"] == 1

    cancelled = client.post(
        f"/api/v1/enterprise/radiology/schedules/{sched2['id']}/cancel",
        headers=rad_h,
        json={"cancellation_reason": "Patient NPO not met"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["scheduling_status"] == "cancelled"

    # 2. State machine transitions, RBAC, duplicate transition, immutable verified report + addendum
    # Duplicate transition: already scheduled -> scheduled fails (409)
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{order1['id']}/transition",
            headers=rad_h,
            json={"target_status": "scheduled"},
        ).status_code
        == 409
    )
    # Invalid jump: scheduled -> verified directly fails (409)
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{order1['id']}/transition",
            headers=rad_h,
            json={"target_status": "verified"},
        ).status_code
        == 409
    )

    # Acquisition by technician succeeds
    acq = client.post(
        f"/api/v1/enterprise/radiology/orders/{order1['id']}/transition",
        headers=tech_h,
        json={"target_status": "acquired", "examination_technique": "CTPA with IV iodinated contrast"},
    )
    assert acq.status_code == 200
    assert acq.json()["status"] == "acquired"

    # Preliminary report (v1)
    prelim = client.post(
        f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/preliminary",
        headers=rad_h,
        json={"findings": "Suspected subsegmental filling defect in RLL pulmonary artery.", "impression": "Possible PE"},
    )
    assert prelim.status_code == 200
    assert prelim.json()["version_number"] == 1
    assert prelim.json()["report_stage"] == "preliminary"

    # Doctor cannot verify final RIS report (403)
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/verify",
            headers=doc_h,
            json={"findings": "Confirmed defect", "impression": "Acute PE"},
        ).status_code
        == 403
    )

    # Radiologist verifies final report (v2)
    final_rep = client.post(
        f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/verify",
        headers=rad_h,
        json={
            "findings": "Confirmed segmental pulmonary embolism in right lower lobe artery.",
            "impression": "Acute right lower lobe pulmonary embolism.",
            "recommendations": "Immediate anticoagulation evaluation per clinical team.",
        },
    )
    assert final_rep.status_code == 200
    assert final_rep.json()["version_number"] == 2
    assert final_rep.json()["report_stage"] == "verified"

    # Direct modification or re-verification on finalized report MUST fail (422)
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/verify",
            headers=rad_h,
            json={"findings": "Attempt overwrite", "impression": "No PE"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{order1['id']}/verify-report",
            headers=rad_h,
            json={"report_findings": "Legacy overwrite attempt"},
        ).status_code
        == 422
    )

    # Issue formal addendum (v3) -> history preserves v1, v2, v3
    addendum = client.post(
        f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/addendum",
        headers=rad_h,
        json={"addendum_reason": "RV/LV ratio measurement added per cardiology request", "findings": "RV/LV ratio < 1.0."},
    )
    assert addendum.status_code == 200
    assert addendum.json()["version_number"] == 3
    assert addendum.json()["report_stage"] == "addendum"

    history = client.get(f"/api/v1/enterprise/radiology/orders/{order1['id']}/reports/history", headers=doc_h)
    assert history.status_code == 200
    assert [v["report_stage"] for v in history.json()] == ["preliminary", "verified", "addendum"]

    # 3. PACS / DICOM Metadata validation, duplicate guards & hierarchy
    assert (
        client.post(
            "/api/v1/enterprise/radiology/pacs/studies",
            headers=rad_h,
            json={
                "imaging_order_id": order1["id"],
                "study_instance_uid": "BAD.01.UID",
                "accession_number": "ACC-BAD",
                "study_description": "Invalid",
            },
        ).status_code
        == 422
    )

    study = client.post(
        "/api/v1/enterprise/radiology/pacs/studies",
        headers=rad_h,
        json={
            "imaging_order_id": order1["id"],
            "study_instance_uid": "1.2.840.113619.2.55.3.604688119.1",
            "accession_number": "ACC-2027-0001",
            "study_description": "CT Chest Pulmonary Angiogram",
            "pacs_ae_title": "CARECONNECT_PACS_SANDBOX",
        },
    )
    assert study.status_code == 201
    study_id = study.json()["id"]

    # Duplicate Study UID rejected (409)
    assert (
        client.post(
            "/api/v1/enterprise/radiology/pacs/studies",
            headers=rad_h,
            json={
                "imaging_order_id": order1["id"],
                "study_instance_uid": "1.2.840.113619.2.55.3.604688119.1",
                "accession_number": "ACC-2027-0002",
                "study_description": "Dup UID",
            },
        ).status_code
        == 409
    )

    series = client.post(
        f"/api/v1/enterprise/radiology/pacs/studies/{study_id}/series",
        headers=tech_h,
        json={"series_instance_uid": "1.2.840.113619.2.55.3.604688119.2", "series_number": 1, "modality_type": "CT", "body_part_examined": "CHEST"},
    )
    assert series.status_code == 201
    series_id = series.json()["id"]

    for idx in (1, 2):
        inst = client.post(
            f"/api/v1/enterprise/radiology/pacs/series/{series_id}/instances",
            headers=tech_h,
            json={"sop_instance_uid": f"1.2.840.113619.2.55.3.604688119.3.{idx}", "instance_number": idx},
        )
        assert inst.status_code == 201

    pacs_bundle = client.get(f"/api/v1/enterprise/radiology/pacs/orders/{order1['id']}", headers=doc_h)
    assert pacs_bundle.status_code == 200
    assert pacs_bundle.json()["pacs_mode"] == "sandbox_metadata_adapter"
    assert len(pacs_bundle.json()["studies"][0]["series"][0]["instances"]) == 2
    assert client.get(f"/api/v1/enterprise/radiology/pacs/orders/{order1['id']}", headers=rad2_h).status_code == 403

    # 4. Critical Imaging Findings & Clinician Acknowledgment
    cf = client.post(
        "/api/v1/enterprise/radiology/critical-findings",
        headers=rad_h,
        json={
            "imaging_order_id": order1["id"],
            "finding_classification": "pulmonary_embolism",
            "criticality_reason": "Acute segmental PE documented on CTPA.",
            "intended_clinician_id": doc_id,
        },
    )
    assert cf.status_code == 201
    cf_id = cf.json()["id"]

    # Unauthorized acknowledgment (radiologist / tech / cross-tenant) fails (403)
    assert client.post(f"/api/v1/enterprise/radiology/critical-findings/{cf_id}/acknowledge", headers=rad_h, json={}).status_code == 403
    assert client.post(f"/api/v1/enterprise/radiology/critical-findings/{cf_id}/acknowledge", headers=tech_h, json={}).status_code == 403

    ack = client.post(
        f"/api/v1/enterprise/radiology/critical-findings/{cf_id}/acknowledge",
        headers=doc_h,
        json={"acknowledgment_notes": "Initiated LMWH anticoagulation protocol."},
    )
    assert ack.status_code == 200
    assert ack.json()["acknowledgment_status"] == "acknowledged"
    assert len(ack.json()["escalation_history"]) == 2

    # Duplicate acknowledgment prevented (409)
    assert client.post(f"/api/v1/enterprise/radiology/critical-findings/{cf_id}/acknowledge", headers=doc_h, json={}).status_code == 409

    # 5. Worklist Search & Operational Analytics
    wl = client.get("/api/v1/enterprise/radiology/worklist?modality=CT&status_filter=addendum", headers=rad_h)
    assert wl.status_code == 200
    assert wl.json()["total"] == 1
    assert wl.json()["items"][0]["id"] == order1["id"]

    ana = client.get("/api/v1/enterprise/radiology/analytics", headers=admin_h).json()
    assert ana["total_orders"] == 2
    assert ana["average_turnaround_minutes"] is not None
    assert ana["critical_acknowledgment_rate_pct"] == 100.0
    assert ana["cancelled_schedules_count"] == 1
    assert ana["rescheduled_schedules_count"] == 1
    assert ana["modality_utilization"]["CT-01"]["scheduled_sessions"] == 1
    assert ana["modality_utilization"]["CT-01"]["booked_minutes"] == 30.0
    assert admin_id is not None and sched1_id is not None


def test_ris_concurrent_modality_booking_protection(tmp_path: Path) -> None:
    db_file = tmp_path / "ris_concurrency.db"
    cfg = Settings(
        app_env="test",
        test_database_url=f"sqlite:///{db_file.as_posix()}",
        rate_limit_per_minute=1000,
    )
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "RIS-CONC", "name": "Concurrent RIS"}).json()
    _, rad_h = _reg_login(client, org["id"], "rad@conc.org", "radiologist")
    _, doc_h = _reg_login(client, org["id"], "doc@conc.org", "doctor")

    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Anil", "last_name": "Deshmukh", "date_of_birth": "1980-01-02", "gender": "male", "phone": "+919800001122"},
    ).json()
    mod = client.post(
        "/api/v1/enterprise/radiology/modalities",
        headers=rad_h,
        json={"modality_code": "MRI-CONC", "name": "3T MRI", "modality_type": "MRI", "location": "B1"},
    ).json()
    o1 = client.post("/api/v1/enterprise/radiology/orders", headers=doc_h, json={"patient_id": patient["id"], "modality": "MRI", "body_part": "Brain", "clinical_indication": "Headache"}).json()
    o2 = client.post("/api/v1/enterprise/radiology/orders", headers=doc_h, json={"patient_id": patient["id"], "modality": "MRI", "body_part": "Spine", "clinical_indication": "Radiculopathy"}).json()

    start_iso = datetime(2027, 6, 1, 10, 0, tzinfo=timezone.utc).isoformat()
    end_iso = datetime(2027, 6, 1, 10, 45, tzinfo=timezone.utc).isoformat()

    def _book(order_id: str) -> int:
        # Each worker uses its own TestClient against shared engine
        with TestClient(create_app(cfg, db_manager=manager)) as local_client:
            res = local_client.post(
                "/api/v1/enterprise/radiology/schedules",
                headers=rad_h,
                json={"imaging_order_id": order_id, "modality_id": mod["id"], "start_time": start_iso, "end_time": end_iso},
            )
            return res.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(_book, [o1["id"], o2["id"]])))

    # Exactly one booking succeeds (201) and the conflicting overlapping slot fails (409)
    assert statuses == [201, 409]
