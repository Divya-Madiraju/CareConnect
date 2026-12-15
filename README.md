# CareConnect

**Enterprise Healthcare Management, Clinical Operations, and Hospital Intelligence Platform**

CareConnect is a multi-tenant, modular healthcare software ecosystem connecting patients, physicians, nurses, hospital administrators, laboratory personnel, pharmacists, billing teams, and insurance coordinators across clinics, multi-branch hospitals, and diagnostic networks.

> **Important Clinical & Compliance Notice:** CareConnect is built for local development and demonstration using synthetic data. Clinical decision-support and AI/ML analytics modules are advisory tools requiring review and authorization by qualified healthcare professionals. No claim of HIPAA, DPDP, ABDM, or medical device regulatory certification is made without formal external validation.

## Architecture Overview

- **Frontend (`frontend/`)**: React 18+, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, React Hook Form, Zod, Recharts.
- **Backend (`backend/`)**: Python, FastAPI, SQLAlchemy (async), Pydantic v2, Alembic migrations, Redis coordination, structured audit logging.
- **Domain Modules (`modules/`)**: Modular clinical, operational, financial, interoperability (HL7 FHIR R4 / ABDM sandbox adapter), and workflow automation domains.
- **Healthcare Intelligence (`ai_engine/`)**: Explainable decision-support models (no-show risk, readmission risk, demand forecasting, document intelligence, report summarization, feedback analytics, administrative chatbot, medical coding assistance).
- **Database (`database/`)**: PostgreSQL primary schema with multi-tenant organization isolation, versioning, soft deletion, and Alembic migrations.

## Quick Start

1. Copy `.env.example` to `.env` and configure database/secrets.
2. Start infrastructure with Docker Compose (`docker compose up -d postgres redis`) or run with SQLite fallback in isolated local test mode.
3. Run backend tests and start the API server.
4. Install frontend dependencies (`npm install`) and start Vite (`npm run dev`).

See `documentation/` for detailed installation, architecture, security, AI governance, and contributor guides.
