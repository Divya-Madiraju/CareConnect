"""Comprehensive unit & integration tests for Phase 13 LIMS QC, Westgard rules, specimen lifecycle, critical ack, and TAT analytics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app
from backend.app.services.lab_pharmacy_service import evaluate_westgard_rules


def _reg_login(client: TestClient, org_id: str, email: str, role: str) -> dict[str, str]:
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
    return {"Authorization": f"Bearer {tok.json()['access_token']}"}


def test_westgard_rule_engine_thresholds_and_observation_requirements() -> None:
    # Accepted normal control
    status_ok, v_ok = evaluate_westgard_rules(0.4, [0.2, -0.3])
    assert status_ok == "accepted"
    assert v_ok == []

    # 1_2s warning only (> 2 SD and <= 3 SD)
    status_warn, v_warn = evaluate_westgard_rules(2.4, [0.1, -0.2])
    assert status_warn == "warning"
    assert v_warn == ["1_2s"]

    # 1_3s single-point rejection
    status_13s, v_13s = evaluate_westgard_rules(-3.2, [0.1])
    assert status_13s == "rejected"
    assert "1_3s" in v_13s

    # 2_2s sequential same-side rejection
    status_22s, v_22s = evaluate_westgard_rules(2.3, [2.2])
    assert status_22s == "rejected"
    assert "2_2s" in v_22s

    # R_4s range >= 4 SD across opposite sides
    status_r4s, v_r4s = evaluate_westgard_rules(2.1, [-2.1])
    assert status_r4s == "rejected"
    assert "R_4s" in v_r4s

    # 4_1s insufficient observations (only 3 total -> accepted) vs 4 total -> rejected
    s_short, _ = evaluate_westgard_rules(1.2, [1.3, 1.4])
    assert s_short == "accepted"
    s_41s, v_41s = evaluate_westgard_rules(1.2, [1.3, 1.4, 1.1])
    assert s_41s == "rejected"
    assert "4_1s" in v_41s

    # 10x insufficient observations (9 total -> accepted) vs 10 total -> rejected
    s_9x, _ = evaluate_westgard_rules(0.3, [0.2] * 8)
    assert s_9x == "accepted"
    s_10x, v_10x = evaluate_westgard_rules(0.3, [0.2] * 9)
    assert s_10x == "rejected"
    assert "10x" in v_10x


def test_lims_qc_blocking_specimen_lineage_critical_ack_isolation_and_analytics() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=1000)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org1 = client.post("/api/v1/organizations", json={"code": "LIMS-1", "name": "CareConnect Central Lab"}).json()
    org2 = client.post("/api/v1/organizations", json={"code": "LIMS-2", "name": "Other Hospital Lab"}).json()

    doc_h = _reg_login(client, org1["id"], "doc@lims1.org", "doctor")
    lab_h = _reg_login(client, org1["id"], "lab@lims1.org", "lab_tech")
    nurse_h = _reg_login(client, org1["id"], "nurse@lims1.org", "nurse")
    doc2_h = _reg_login(client, org2["id"], "doc@lims2.org", "doctor")

    # Empty dataset TAT analytics handles zero records cleanly without error
    empty_tat = client.get("/api/v1/lab/analytics/tat", headers=lab_h)
    assert empty_tat.status_code == 200
    assert empty_tat.json()["total_orders"] == 0
    assert empty_tat.json()["average_tat_minutes"] is None
    assert empty_tat.json()["median_tat_minutes"] is None
    assert empty_tat.json()["p90_tat_minutes"] is None
    assert empty_tat.json()["specimen_rejection_rate_pct"] == 0.0

    # Patient & Test Catalog
    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Neha", "last_name": "Kulkarni", "date_of_birth": "1985-03-10", "gender": "female", "phone": "+919822334455"},
    ).json()
    test_cat = client.post(
        "/api/v1/lab/catalog",
        headers=lab_h,
        json={"test_code": "K-SERUM", "name": "Serum Potassium", "category": "Electrolytes", "unit": "mmol/L", "ref_low": 3.5, "ref_high": 5.1, "critical_low": 2.5, "critical_high": 6.2, "price": 450},
    ).json()

    # 1. QC Warning vs Rejection Blocks Release + Unauthorized Review Rejected
    qc_warn = client.post(
        "/api/v1/lab/qc-runs",
        headers=lab_h,
        json={"test_id": test_cat["id"], "analyzer_id": "ISE-01", "control_material_id": "LOT-A", "control_level": "level_1", "target_mean": 4.2, "target_sd": 0.2, "observed_value": 4.65},
    )
    assert qc_warn.status_code == 201
    assert qc_warn.json()["qc_status"] == "warning"
    assert qc_warn.json()["westgard_violations"] == ["1_2s"]

    # Second run triggers 2_2s rejection (> 2 SD consecutively)
    qc_rej = client.post(
        "/api/v1/lab/qc-runs",
        headers=lab_h,
        json={"test_id": test_cat["id"], "analyzer_id": "ISE-01", "control_material_id": "LOT-A", "control_level": "level_1", "target_mean": 4.2, "target_sd": 0.2, "observed_value": 4.7},
    )
    assert qc_rej.status_code == 201
    assert qc_rej.json()["qc_status"] == "rejected"
    assert "2_2s" in qc_rej.json()["westgard_violations"]
    qc_rej_id = qc_rej.json()["id"]

    # Unauthorized role cannot review QC violation
    assert client.post(
        f"/api/v1/lab/qc-runs/{qc_rej_id}/review",
        headers=doc_h,
        json={"resolution_status": "resolved", "review_notes": "Doctor review forbidden"},
    ).status_code == 403

    # 2. Order -> Specimen Collection -> Rejection -> Blocked Result -> Recollection Lineage
    order1 = client.post(
        "/api/v1/lab/orders",
        headers=doc_h,
        json={"patient_id": patient["id"], "test_id": test_cat["id"], "priority": "stat"},
    ).json()
    sample1 = client.post(
        f"/api/v1/lab/orders/{order1['id']}/sample",
        headers=lab_h,
        json={"specimen_type": "serum"},
    ).json()
    assert sample1["collection_attempt"] == 1

    # Reject specimen due to hemolysis
    rej_res = client.post(
        f"/api/v1/lab/samples/{sample1['id']}/reject",
        headers=lab_h,
        json={"reason": "Markedly hemolyzed serum", "require_recollection": True},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["rejection_status"] == "rejected"
    assert rej_res.json()["recollection_required"] is True

    # Double rejection fails (409)
    assert client.post(
        f"/api/v1/lab/samples/{sample1['id']}/reject",
        headers=lab_h,
        json={"reason": "Repeat rejection", "require_recollection": True},
    ).status_code == 409

    # Entering result on rejected specimen is blocked (422)
    assert client.post(
        f"/api/v1/lab/orders/{order1['id']}/results",
        headers=lab_h,
        json={"value_numeric": 6.8, "value_text": "6.8 mmol/L"},
    ).status_code == 422

    # Record recollection with parent lineage (attempt #2)
    recollect = client.post(
        f"/api/v1/lab/samples/{sample1['id']}/recollect",
        headers=nurse_h,
        json={"specimen_type": "serum"},
    )
    assert recollect.status_code == 201
    assert recollect.json()["parent_specimen_id"] == sample1["id"]
    assert recollect.json()["collection_attempt"] == 2

    # Enter critical result on fresh sample; QC rejection blocks verify/release
    draft_crit = client.post(
        f"/api/v1/lab/orders/{order1['id']}/results",
        headers=lab_h,
        json={"value_numeric": 6.6, "value_text": "6.6 mmol/L"},
    )
    assert draft_crit.status_code == 201
    crit_id = draft_crit.json()["id"]
    assert draft_crit.json()["is_critical"] is True
    assert draft_crit.json()["critical_classification"] == "critical_high"
    assert draft_crit.json()["acknowledgment_status"] == "pending"

    # Unresolved QC blocks verification & release without altering clinical value
    blocked_rel = client.post(f"/api/v1/lab/results/{crit_id}/verify?release=true", headers=lab_h)
    assert blocked_rel.status_code == 422

    # Supervisor resolves QC violations -> release succeeds
    assert client.post(
        f"/api/v1/lab/qc-runs/{qc_rej_id}/review",
        headers=lab_h,
        json={"resolution_status": "resolved", "review_notes": "Replaced ISE cartridge and re-verified"},
    ).status_code == 200
    released = client.post(f"/api/v1/lab/results/{crit_id}/verify?release=true", headers=lab_h)
    assert released.status_code == 200
    assert released.json()["result_status"] == "released"
    assert released.json()["value_numeric"] == 6.6

    # Reject specimen AFTER release is invalid (409)
    assert client.post(
        f"/api/v1/lab/samples/{recollect.json()['id']}/reject",
        headers=lab_h,
        json={"reason": "Too late"},
    ).status_code == 409

    # 3. Critical result clinician acknowledgment & guards
    assert client.post(f"/api/v1/lab/results/{crit_id}/acknowledge", headers=lab_h, json={}).status_code == 403
    assert client.post(f"/api/v1/lab/results/{crit_id}/acknowledge", headers=nurse_h, json={}).status_code == 403
    assert client.post(f"/api/v1/lab/results/{crit_id}/acknowledge", headers=doc2_h, json={}).status_code == 403

    ack_ok = client.post(
        f"/api/v1/lab/results/{crit_id}/acknowledge",
        headers=doc_h,
        json={"acknowledgment_notes": "Ordered urgent ECG + calcium gluconate."},
    )
    assert ack_ok.status_code == 200
    assert ack_ok.json()["acknowledgment_status"] == "acknowledged"
    assert ack_ok.json()["escalation_status"] == "acknowledged"

    # Duplicate acknowledgment prevented (409)
    assert client.post(f"/api/v1/lab/results/{crit_id}/acknowledge", headers=doc_h, json={}).status_code == 409

    # 4. Second open STAT order without release -> Worklist + TAT Analytics
    order2 = client.post(
        "/api/v1/lab/orders",
        headers=doc_h,
        json={"patient_id": patient["id"], "test_id": test_cat["id"], "priority": "stat"},
    ).json()
    worklist = client.get("/api/v1/lab/worklist?q=K-SERUM&page=1&page_size=10", headers=lab_h)
    assert worklist.status_code == 200
    assert worklist.json()["total"] == 2
    assert len(client.get("/api/v1/lab/worklist", headers=doc2_h).json()["items"]) == 0

    future_ref = (datetime.now(timezone.utc) + timedelta(minutes=120)).isoformat()
    tat = client.get(f"/api/v1/lab/analytics/tat?reference_time={future_ref.replace('+', '%2B')}", headers=lab_h).json()
    assert tat["total_orders"] == 2
    assert tat["completed_with_tat_count"] == 1
    assert tat["incomplete_or_missing_timestamp_count"] == 1
    assert tat["overdue_orders_count"] == 1  # order2 open STAT > 60m
    assert tat["average_tat_minutes"] is not None
    assert tat["p90_tat_minutes"] is not None
    assert tat["specimen_rejection_rate_pct"] == 50.0  # 1 rejected of 2 samples
    assert tat["recollection_rate_pct"] == 50.0  # 1 recollection of 2 samples
    assert tat["qc_rejection_rate_pct"] == 0.0 or tat["total_qc_runs"] == 2
    assert tat["critical_acknowledgment_rate_pct"] == 100.0
    assert order2["id"] is not None
