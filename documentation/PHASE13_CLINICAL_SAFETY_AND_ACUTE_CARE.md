# Phase 13 (PRs #42–#49) – Clinical Safety, Pharmacy FEFO & Acute Care Enhancements

## Overview
Extends CareConnect's core clinical, diagnostic, inpatient, and billing workflows with safety pre-checks, acuity monitoring, inventory risk controls, and operational telemetry.

## Implemented Enhancements (PRs #42–#49)
1. **Pharmacy FEFO Inventory & Returns (`PR #42`, `/api/v1/pharmacy/*`)**
   - Formulary listing (`GET /medicines`), low-stock threshold deficit alerts (`GET /inventory/low-stock`), and inventory risk summary (`GET /inventory/summary`).
   - Auditable dispense return processing (`POST /dispenses/{dispense_id}/return`) that restocks unexpired batches only and blocks duplicate returns (`409 Conflict`).

2. **Prescription Safety Pre-Check & Pediatric Guardrails (`PR #43`, `/api/v1/prescriptions/*`)**
   - Non-persisting safety evaluation preview (`POST /safety-preview`) reporting blocking count, override requirements, and pediatric status.
   - Pediatric salicylate (Reye syndrome) advisory check for patients under 16 years and reference listing endpoints (`GET /references/medications`, `GET /references/interactions`).

3. **EHR NEWS2 Early Warning & SOAP Completeness (`PR #44`, `/api/v1/ehr/*`)**
   - Advisory NEWS2 physiological scoring (`GET /patients/{patient_id}/news2`) across respiratory rate, SpO2, systolic BP, heart rate, and temperature.
   - Encounter documentation completeness scoring (`GET /encounters/{encounter_id}/completeness`) checking vitals, signed clinical notes, SOAP sections, and coded conditions.

4. **Patient Deduplication Scoring & Consent Summary (`PR #45`, `/api/v1/patients/*`)**
   - Weighted fuzzy duplicate candidate scoring (`POST /duplicate-score`) combining name similarity, DOB, phone, and email signals.
   - Patient consent lifecycle summary (`GET /patients/{patient_id}/consents/summary`) tracking active, revoked, expired, and expiring-soon consents.

5. **Appointment Availability Matrix & Waitlist Promotion (`PR #46`, `/api/v1/appointments/*`)**
   - Multi-provider daily slot matrix (`GET /availability-matrix`) and conflict-safe waitlist promotion (`POST /waitlist/{waitlist_id}/promote`).

6. **Inpatient Occupancy & Emergency SLA Monitoring (`PR #47`, `/api/v1/operations/*`)**
   - Per-ward bed occupancy percentages (`GET /beds/occupancy`) and acuity-stratified ED triage SLA breach tracking (`GET /emergency/sla-status`).

7. **Billing Ledger & Insurance Claims Reconciliation (`PR #48`, `/api/v1/billing/*`)**
   - Filterable invoice ledger (`GET /invoices`), itemized net patient balance (`GET /invoices/{invoice_id}/balance`), and sandbox claims summary (`GET /insurance/claims/summary`).

8. **ICU Weaning Summary & Ambulance Fleet Telemetry (`PR #49`, `/api/v1/critical-care/*`)**
   - ICU stay weaning readiness and cumulative fluid balance summary (`GET /icu/stays/{icu_stay_id}/summary`) and EMS fleet dispatch telemetry (`GET /ambulances/telemetry`).
