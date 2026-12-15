"""Locust load testing profile for CareConnect API performance verification."""

from __future__ import annotations

from locust import HttpUser, between, task


class CareConnectApiUser(HttpUser):
    wait_time = between(0.5, 2.0)

    @task(3)
    def health_probe(self) -> None:
        self.client.get("/api/v1/health")

    @task(1)
    def readiness_probe(self) -> None:
        self.client.get("/api/v1/health/ready")
