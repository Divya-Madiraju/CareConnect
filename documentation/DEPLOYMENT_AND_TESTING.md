# Deployment, Local Development, and Testing Guide

## 1. Local Development (Without Docker)
1. Copy `.env.example` to `.env`.
2. Install Python dependencies (`pip install -r backend/requirements.txt`).
3. Seed synthetic demo data:
   ```powershell
   python scripts/seed_demo_data.py
   ```
4. Start FastAPI backend:
   ```powershell
   uvicorn backend.app.main:app --reload --port 8000
   ```
5. Install and start React frontend:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

## 2. Docker Compose Stack (PostgreSQL + Redis + Nginx)
```powershell
docker compose up -d --build
```
Services defined in `docker-compose.yml`: `postgres` (16-alpine), `redis` (7-alpine), `backend` (FastAPI), `frontend` (Vite static Nginx), and `nginx` reverse proxy.

## 3. Automated Testing & LOC Verification
- **Backend unit & integration suite**: `python -m pytest -v`
- **Frontend typecheck, Vitest, and Vite build**:
  ```powershell
  cd frontend
  npm run typecheck
  npm run test -- --run
  npm run build
  ```
- **First-party LOC audit**: `python scripts/count_loc.py` (excludes `node_modules`, `.venv`, build outputs, and datasets).

## 4. Backup & Recovery (PostgreSQL)
- Logical backup: `pg_dump -Fc -U careconnect careconnect > careconnect_backup.dump`
- Restore: `pg_restore -d careconnect --clean --if-exists careconnect_backup.dump`
- Verify restoration by hitting `/api/v1/health/ready` and checking `audit_events` row integrity.
