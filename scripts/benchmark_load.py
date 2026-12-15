"""Concurrent HTTP load and throughput benchmark for live CareConnect API servers.

Measures real end-to-end latency percentiles (p50, p95, p99), throughput (RPS),
and error rates across authentication, patient search, appointment scheduling,
calendar queries, and operational analytics.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
import statistics
import threading
import time
from typing import Any

import httpx


@dataclass
class MetricBucket:
    latencies_ms: list[float] = field(default_factory=list)
    success_count: int = 0
    error_count: int = 0
    status_codes: dict[int, int] = field(default_factory=dict)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def run_benchmark(
    base_url: str,
    org_id: str,
    workers: int = 8,
    iterations_per_worker: int = 12,
    email: str = "admin@demo.careconnect.org",
    password: str = "DemoPass123!",
) -> dict[str, Any]:
    buckets: dict[str, MetricBucket] = {}
    lock = threading.Lock()

    def record(name: str, elapsed_ms: float, status_code: int, ok: bool) -> None:
        with lock:
            bucket = buckets.setdefault(name, MetricBucket())
            bucket.latencies_ms.append(elapsed_ms)
            bucket.status_codes[status_code] = bucket.status_codes.get(status_code, 0) + 1
            if ok:
                bucket.success_count += 1
            else:
                bucket.error_count += 1

    # Seed reference IDs (patient + doctor) once before spawning workers
    with httpx.Client(base_url=base_url, timeout=15.0) as bootstrap:
        login_res = bootstrap.post(
            "/api/v1/auth/login",
            json={"organization_id": org_id, "email": email, "password": password},
        )
        if login_res.status_code != 200:
            raise RuntimeError(f"Bootstrap login failed: {login_res.status_code} {login_res.text}")
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        patients = bootstrap.get("/api/v1/patients?page=1&page_size=5", headers=headers).json()["items"]
        doctors = bootstrap.get("/api/v1/appointments/doctors", headers=headers).json()
        if not patients or not doctors:
            raise RuntimeError("Seeded environment missing patients or doctors")
        patient_id = patients[0]["id"]
        doctor_id = doctors[0]["id"]

    # Unique Monday-Friday 09:00-12:30 UTC slots (8 slots/day, 25-min step) so every booking fits DoctorSchedule
    slot_counter = 0
    slot_lock = threading.Lock()
    slot_base = datetime(2028, 3, 6, 9, 0, tzinfo=timezone.utc)  # Monday

    def next_slot_iso() -> str:
        nonlocal slot_counter
        with slot_lock:
            idx = slot_counter
            slot_counter += 1
        weekday_idx, slot_in_day = divmod(idx, 8)
        weeks, dow = divmod(weekday_idx, 5)
        dt = slot_base + timedelta(weeks=weeks, days=dow, minutes=25 * slot_in_day)
        return dt.isoformat()

    def worker_fn(worker_idx: int) -> None:
        with httpx.Client(base_url=base_url, timeout=15.0) as client:
            # 1) Measure login once per worker
            t0 = time.perf_counter()
            r_login = client.post(
                "/api/v1/auth/login",
                json={"organization_id": org_id, "email": email, "password": password},
            )
            record("POST /api/v1/auth/login", (time.perf_counter() - t0) * 1000, r_login.status_code, r_login.status_code == 200)
            w_token = r_login.json().get("access_token", token)
            w_headers = {"Authorization": f"Bearer {w_token}"}

            for idx in range(iterations_per_worker):
                # Health check
                t0 = time.perf_counter()
                r_health = client.get("/api/v1/health/ready")
                record("GET /api/v1/health/ready", (time.perf_counter() - t0) * 1000, r_health.status_code, r_health.status_code == 200)

                # Patient search
                t0 = time.perf_counter()
                r_pat = client.get("/api/v1/patients?page=1&page_size=20", headers=w_headers)
                record("GET /api/v1/patients", (time.perf_counter() - t0) * 1000, r_pat.status_code, r_pat.status_code == 200)

                # Appointment calendar
                t0 = time.perf_counter()
                r_cal = client.get("/api/v1/appointments/calendar", headers=w_headers)
                record("GET /api/v1/appointments/calendar", (time.perf_counter() - t0) * 1000, r_cal.status_code, r_cal.status_code == 200)

                # Operational analytics
                t0 = time.perf_counter()
                r_ana = client.get("/api/v1/analytics/operational", headers=w_headers)
                record("GET /api/v1/analytics/operational", (time.perf_counter() - t0) * 1000, r_ana.status_code, r_ana.status_code == 200)

                # Appointment scheduling write (1 write per 3 read iterations)
                if idx % 3 == 0:
                    t0 = time.perf_counter()
                    r_book = client.post(
                        "/api/v1/appointments",
                        headers=w_headers,
                        json={
                            "patient_id": patient_id,
                            "doctor_id": doctor_id,
                            "scheduled_start": next_slot_iso(),
                            "appointment_type": "scheduled",
                            "reason": f"Load test worker {worker_idx} iter {idx}",
                        },
                    )
                    record(
                        "POST /api/v1/appointments",
                        (time.perf_counter() - t0) * 1000,
                        r_book.status_code,
                        r_book.status_code == 201,
                    )

    wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker_fn, i) for i in range(workers)]
        for fut in as_completed(futures):
            fut.result()
    wall_seconds = round(time.perf_counter() - wall_start, 3)

    endpoints_summary: dict[str, Any] = {}
    total_requests = 0
    total_errors = 0
    all_latencies: list[float] = []
    for name, bucket in sorted(buckets.items()):
        sorted_lat = sorted(bucket.latencies_ms)
        count = bucket.success_count + bucket.error_count
        total_requests += count
        total_errors += bucket.error_count
        all_latencies.extend(sorted_lat)
        endpoints_summary[name] = {
            "requests": count,
            "success": bucket.success_count,
            "errors": bucket.error_count,
            "rps": round(count / wall_seconds, 2) if wall_seconds > 0 else 0.0,
            "avg_ms": round(statistics.mean(sorted_lat), 2) if sorted_lat else 0.0,
            "p50_ms": _percentile(sorted_lat, 50),
            "p95_ms": _percentile(sorted_lat, 95),
            "p99_ms": _percentile(sorted_lat, 99),
            "status_codes": bucket.status_codes,
        }

    all_sorted = sorted(all_latencies)
    return {
        "base_url": base_url,
        "workers": workers,
        "iterations_per_worker": iterations_per_worker,
        "duration_seconds": wall_seconds,
        "total_requests": total_requests,
        "total_errors": total_errors,
        "error_rate_percent": round((total_errors / total_requests) * 100, 3) if total_requests else 0.0,
        "overall_rps": round(total_requests / wall_seconds, 2) if wall_seconds > 0 else 0.0,
        "overall_p50_ms": _percentile(all_sorted, 50),
        "overall_p95_ms": _percentile(all_sorted, 95),
        "overall_p99_ms": _percentile(all_sorted, 99),
        "endpoints": endpoints_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CareConnect concurrent HTTP load benchmark")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--org-id", default=os.environ.get("CARECONNECT_DEMO_ORG_ID", ""))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--iterations", type=int, default=12)
    args = parser.parse_args()
    if not args.org_id:
        raise SystemExit("Provide --org-id or CARECONNECT_DEMO_ORG_ID")
    report = run_benchmark(
        base_url=args.base_url,
        org_id=args.org_id,
        workers=args.workers,
        iterations_per_worker=args.iterations,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
