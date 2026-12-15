# Phase 13 – PR #40: Laboratory Information Management System (LIMS) Expansion

## Summary
Expands the CareConnect LIMS module (`/api/v1/lab/*`) with Westgard analyzer quality control, full specimen rejection and recollection lineage tracking, clinician-only critical result acknowledgment, turnaround-time (TAT) analytics, and searchable worklists.

## Database & Migration Changes
- Added table `lab_qc_runs` (`LabQualityControlRun`) tracking analyzer ID, control material/level, expected ±2 SD limits, z-score deviation, QC status (`accepted`, `warning`, `rejected`, `resolved`), Westgard rule violations, and supervisor review metadata.
- Extended `lab_samples` (`LabSample`) with `rejection_status`, `rejection_reason`, `rejected_by_user_id`, `rejected_at`, `recollection_required`, `parent_specimen_id`, `collection_attempt`, and `lifecycle_history`.
- Extended `lab_results` (`LabResult`) with `critical_classification`, `criticality_reason`, `acknowledgment_status`, `acknowledged_by_user_id`, `acknowledged_at`, and `escalation_status`.
- Alembic revision: `acf0f202d9eb_phase13_lims_qc_specimen_critical_ack.py` (extends `9cd2b2c8fb05`).

## API Endpoints (`/api/v1/lab`)
- `GET /api/v1/lab/catalog`
- `GET /api/v1/lab/worklist` (searchable `q`, `status_filter`, `priority`, `test_id`, paginated)
- `POST /api/v1/lab/qc-runs`, `GET /api/v1/lab/qc-runs`, `POST /api/v1/lab/qc-runs/{qc_run_id}/review`
- `POST /api/v1/lab/samples/{sample_id}/reject`, `POST /api/v1/lab/samples/{sample_id}/request-recollection`, `POST /api/v1/lab/samples/{sample_id}/recollect`
- `GET /api/v1/lab/critical-results`, `POST /api/v1/lab/results/{result_id}/acknowledge`
- `GET /api/v1/lab/analytics/tat`

## Clinical Governance & Limitations
- Unresolved QC rejections (`qc_status == "rejected"`) and rejected specimens block draft/release transitions without modifying previously entered patient numeric values.
- Only clinicians (`doctor`, `emergency_clinician`, `super_admin` with `ehr:write`) may acknowledge critical results; duplicate acknowledgments are rejected (`409 Conflict`).
- Automated HL7/ASTM analyzer device feeds are not connected in local development mode; QC and sample entries occur via authenticated REST/UI workflows.
