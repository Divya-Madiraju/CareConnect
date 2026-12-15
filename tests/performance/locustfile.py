"""Authenticated Locust load testing profile for CareConnect live API benchmarks."""

from __future__ import annotations

import os
from locust import HttpUser, between, task


class CareConnectApiUser(HttpUser):
    wait_time = between(0.1, 0.4)
    token: str | None = None
    org_id: str | None = None

    def on_start(self) -> None:
        self.org_id = os.environ.get("CARECONNECT_DEMO_ORG_ID", "")
        if not self.org_id:
            return
        res = self.client.post(
            "/api/v1/auth/login",
            json={
                "organization_id": self.org_id,
                "email": "admin@demo.careconnect.org",
                "password": "DemoPass123!",
            },
            name="/api/v1/auth/login",
        )
        if res.status_code == 200:
            self.token = res.json()["access_token"]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(3)
    def health_probe(self) -> None:
        self.client.get("/api/v1/health", name="/api/v1/health")

    @task(3)
    def search_patients(self) -> None:
        if self.token:
            self.client.get("/api/v1/patients?page=1&page_size=20", headers=self._headers(), name="/api/v1/patients")

    @task(2)
    def calendar_view(self) -> None:
        if self.token:
            self.client.get("/api/v1/appointments/calendar", headers=self._headers(), name="/api/v1/appointments/calendar")

    @task(2)
    def operational_analytics(self) -> None:
        if self.token:
            self.client.get("/api/v1/analytics/operational", headers=self._headers(), name="/api/v1/analytics/operational")
