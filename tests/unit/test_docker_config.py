"""Validation tests for Docker Compose and container definitions."""

from pathlib import Path
import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_docker_compose_defines_required_services() -> None:
    compose_path = ROOT / "docker-compose.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = data["services"]
    for required in ("postgres", "redis", "backend", "frontend", "nginx"):
        assert required in services
    assert "healthcheck" in services["postgres"]
    assert "healthcheck" in services["redis"]
    assert "healthcheck" in services["backend"]


def test_dockerfiles_and_nginx_exist() -> None:
    assert (ROOT / "docker" / "backend.Dockerfile").is_file()
    assert (ROOT / "docker" / "frontend.Dockerfile").is_file()
    nginx_conf = (ROOT / "docker" / "nginx.conf").read_text(encoding="utf-8")
    assert "location /api/" in nginx_conf
    assert "X-Content-Type-Options" in nginx_conf
