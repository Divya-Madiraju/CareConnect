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

### Windows Host Requirements for Docker Desktop (WSL2 Backend)
If `docker compose` fails to connect to `//./pipe/dockerDesktopLinuxEngine`:
1. Enable Windows optional components **Virtual Machine Platform** and **Windows Subsystem for Linux** (`dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart` and `VirtualMachinePlatform`) and ensure CPU virtualization is enabled in BIOS/UEFI.
2. Reboot Windows, verify `wsl --status` and `wsl --list -v` show `docker-desktop` v2 running, then start Docker Desktop.
3. Run `alembic upgrade head` against the running PostgreSQL instance (`DATABASE_URL=postgresql+psycopg://careconnect:careconnect@localhost:5432/careconnect`).

## 3. Automated Testing, Live E2E & Load Benchmarking
- **Backend unit, integration, & security suite**: `python -m pytest -v`
- **Frontend typecheck, Vitest, and Vite build**:
  ```powershell
  cd frontend
  npm run typecheck
  npm run test -- --run
  npm run build
  ```
- **Live Browser End-to-End (Playwright + Chrome)**:
  Start backend (`uvicorn backend.app.main:app --port 8000`) and frontend (`npm run dev -- --port 5173`), export `CARECONNECT_DEMO_ORG_ID`, then run:
  ```powershell
  cd frontend
  npx playwright test --reporter=list
  ```
- **Concurrent API Load Benchmark & Locust**:
  ```powershell
  python scripts/benchmark_load.py --base-url http://127.0.0.1:8000 --org-id <ORG_ID> --workers 8 --iterations 15
  locust -f tests/performance/locustfile.py --headless --host http://127.0.0.1:8000 -u 10 -r 2 -t 15s
  ```
  *(Note: On Python 3.14 Windows, gevent-based Locust CLI runners may terminate prematurely; use `scripts/benchmark_load.py` with `httpx` + `ThreadPoolExecutor` for deterministic latency/throughput benchmarking.)*
- **First-party LOC audit**: `python scripts/count_loc.py` (excludes `node_modules`, `.venv`, build outputs, and datasets).
- **Offline OpenAPI export & repository hygiene check**: `python scripts/export_openapi.py` (validates core platform entrypoints and checks for stray SQLite artifacts).

## 4. Backup & Recovery (PostgreSQL & SQLite Verification)
- Logical backup: `pg_dump -Fc -U careconnect careconnect > careconnect_backup.dump`
- Restore: `pg_restore -d careconnect --clean --if-exists careconnect_backup.dump`
- Local SQLite hot backup & table-count manifest verification: `scripts/backup_restore_verify.py` (`backup_sqlite_database`, `verify_backup_manifest`, `restore_and_verify_sqlite`).
- Verify restoration by hitting `/api/v1/health/ready`, `/api/v1/health/db`, `/api/v1/health/telemetry`, and `/api/v1/organizations/audit-events/summary`.
