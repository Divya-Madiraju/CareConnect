# CareConnect System Architecture

## 1. Platform Overview
CareConnect is a multi-tenant healthcare management and hospital intelligence platform built with a **FastAPI** backend, **SQLAlchemy 2.0** relational domain layer (PostgreSQL primary, SQLite test/local fallback), **React + TypeScript + Tailwind CSS** clinical portals, **Scikit-learn/NumPy** advisory intelligence models, **HL7 FHIR R4** interoperability mappers, and **Docker Compose** deployment definitions.

## 2. Core Domain Boundaries
- **Identity & Multi-Tenancy (`backend/app/models/organization.py`, `auth.py`)**: Organization -> Hospital -> Branch -> Department hierarchy, Argon2 password hashing, JWT access/refresh rotation, TOTP MFA, RBAC permission matrix, and audited emergency Break-Glass grants.
- **Patient Registry (`patient.py`)**: Master Patient Index (MRN), duplicate candidate detection, emergency contacts, granular consent records, and audited patient data export.
- **Appointments (`appointment.py`)**: Doctor profiles, weekly availability blocks, slot generation, overlap conflict detection, rescheduling, cancellation, no-show tracking, and waiting lists.
- **Electronic Health Records (`ehr.py`)**: Encounters, non-destructive versioned clinical notes (`ClinicalNote` appends version `N+1` instead of overwriting), allergies, ICD-10 conditions, vitals, and immunizations.
- **Prescriptions (`prescription.py`)**: Prescriber-attributed medication orders with allergy cross-checks, duplicate therapy alerts, curated drug-drug interaction checks, dose range checks, pharmacist verification, and ReportLab PDF export.
- **Hospital Operations (`operations.py`)**: Wards, rooms, beds, inpatient admission/transfer/discharge with length-of-stay tracking, nursing shift assignments/notes, and non-blocking Emergency Department triage.
- **Laboratory & Pharmacy (`lab_pharmacy.py`)**: LIMS sample collection, draft vs verified/released isolation, critical value escalation, and FEFO (First Expired, First Out) pharmacy dispensing.
- **Billing & Insurance (`billing.py`)**: Itemized invoices, tax/discounts, partial/full payments, refunds, financial summary reporting, and sandbox insurance claim lifecycle.
- **Enterprise Clinical Modules (`enterprise.py`)**: Telemedicine (explicit consent gate), Blood Bank (mandatory compatibility verification), Radiology imaging orders/reports, Operating Theatre conflict-checked surgery scheduling, Medical Equipment, and Quality Safety Incidents.
- **Interoperability & Automation (`modules/`)**: HL7 FHIR R4 resource mappers, `DiagnosticReport`/`Immunization` `$everything` bundle export, `Bundle/$validate`, ABDM/ABHA sandbox linking previews, PHI-redacting notification adapters, and dry-run/approval-gated workflow automation.
- **Clinical AI, Command Center & Governance (`ai_engine/`, `command_center`, `financial_intelligence`, `assets`)**: Advisory ML models (triage red-flag screening, readmission intervention suggestions, batch anomaly/drift alerts, governance model card validation), executive scorecards, financial alerts, and medical asset calibration monitoring.
- **Resilience, Caching, Workers & Observability (`core/cache.py`, `workers/task_queue.py`, `middleware/`, `api/v1/health.py`)**: Tenant-prefixed cache key builder (`build_scoped_key`) with hit/miss telemetry, exponential retry backoff and dead-letter queue diagnostics, slow-request ASGI middleware logging, and `/api/v1/health/db` + `/api/v1/health/telemetry` probes.

## 3. Core Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ HOSPITALS : owns
    HOSPITALS ||--o{ BRANCHES : contains
    BRANCHES ||--o{ DEPARTMENTS : houses
    ORGANIZATIONS ||--o{ USERS : scopes
    ORGANIZATIONS ||--o{ PATIENTS : isolates
    PATIENTS ||--o{ APPOINTMENTS : books
    DOCTOR_PROFILES ||--o{ APPOINTMENTS : conducts
    PATIENTS ||--o{ EHR_ENCOUNTERS : has
    EHR_ENCOUNTERS ||--o{ EHR_CLINICAL_NOTES : records
    PATIENTS ||--o{ PRESCRIPTIONS : receives
    PATIENTS ||--o{ ADMISSIONS : undergoes
    BEDS ||--o{ ADMISSIONS : allocates
    PATIENTS ||--o{ LAB_ORDERS : orders
    PRESCRIPTIONS ||--o{ PHARMACY_DISPENSES : fulfills
    PATIENTS ||--o{ BILLING_INVOICES : billed
    BILLING_INVOICES ||--o{ INSURANCE_CLAIMS : claims
```
