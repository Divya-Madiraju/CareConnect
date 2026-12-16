# CareConnect

**Enterprise Healthcare Management, Clinical Operations, and Hospital Intelligence Platform**

CareConnect is a multi-tenant, modular healthcare software ecosystem connecting patients, physicians, nurses, hospital administrators, laboratory personnel, pharmacists, billing teams, and insurance coordinators across clinics, multi-branch hospitals, and diagnostic networks.

> **Important Clinical & Compliance Notice:** CareConnect is built for local development and demonstration using synthetic data. Clinical decision-support and AI/ML analytics modules are advisory tools requiring review and authorization by qualified healthcare professionals. No claim of HIPAA, DPDP, ABDM, or medical device regulatory certification is made without formal external validation.

## Architecture Overview

- **Frontend (`frontend/`)**: React 18+, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, React Hook Form, Zod, Recharts.
- **Backend (`backend/`)**: Python, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic migrations, Redis cache/task-queue coordination with in-memory fallback, security headers/rate-limiting middleware, and SHA-256 verifiable structured audit logging.
- **Domain Modules (`modules/`)**: Modular clinical, operational, financial, interoperability (HL7 FHIR R4 `$everything`/`$validate` and ABDM sandbox adapter), and dry-run/approval-gated workflow automation domains.
- **Healthcare Intelligence (`ai_engine/`)**: Explainable decision-support models (no-show risk, readmission risk & interventions, triage red-flag screening, demand forecasting, drift/anomaly detection, governance model card validation, document intelligence, report summarization, feedback analytics, and administrative chatbot).
- **Database & Tooling (`database/`, `scripts/`)**: PostgreSQL primary schema with SQLite fallback, Alembic migrations, idempotent demo seeding (`scripts/seed_demo_data.py`), backup integrity verification (`scripts/backup_restore_verify.py`), OpenAPI export (`scripts/export_openapi.py`), and first-party LOC tracking (`scripts/count_loc.py`).

## Quick Start

1. Copy `.env.example` to `.env` and configure database/secrets.
2. Start infrastructure with Docker Compose (`docker compose up -d postgres redis`) or run with SQLite fallback in isolated local test mode.
3. Run backend tests and start the API server.
4. Install frontend dependencies (`npm install`) and start Vite (`npm run dev`).

See `documentation/` for detailed installation, architecture, security, AI governance, and contributor guides.
