"""Generic tenant-isolated repository for CareConnect relational models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ResourceNotFoundError, TenantIsolationError

ModelT = TypeVar("ModelT")


class TenantScopedRepository(Generic[ModelT]):
    """Base repository ensuring every query is scoped to an organization tenant."""

    def __init__(self, model: type[ModelT], session: Session) -> None:
        self.model = model
        self.session = session

    def _base_query(self, organization_id: str, *, include_deleted: bool = False):
        stmt = select(self.model)
        if hasattr(self.model, "organization_id"):
            stmt = stmt.where(self.model.organization_id == organization_id)
        if not include_deleted and hasattr(self.model, "is_deleted"):
            stmt = stmt.where(self.model.is_deleted.is_(False))
        return stmt

    def get_by_id(
        self,
        record_id: str,
        organization_id: str,
        *,
        include_deleted: bool = False,
    ) -> ModelT:
        raw = self.session.get(self.model, record_id)
        if raw is None:
            raise ResourceNotFoundError(
                f"{self.model.__name__} not found.",
                details={"id": record_id},
            )
        if hasattr(raw, "organization_id") and raw.organization_id != organization_id:
            raise TenantIsolationError(
                "Access denied across organization boundaries.",
                details={"resource": self.model.__name__, "id": record_id},
            )
        if not include_deleted and getattr(raw, "is_deleted", False):
            raise ResourceNotFoundError(
                f"{self.model.__name__} not found.",
                details={"id": record_id},
            )
        return raw

    def list(
        self,
        organization_id: str,
        *,
        offset: int = 0,
        limit: int = 20,
        include_deleted: bool = False,
    ) -> tuple[list[ModelT], int]:
        base = self._base_query(organization_id, include_deleted=include_deleted)
        count_stmt = select(func.count()).select_from(base.subquery())
        total = self.session.scalar(count_stmt) or 0
        rows = list(self.session.scalars(base.offset(offset).limit(limit)).all())
        return rows, int(total)

    def create(self, entity: ModelT) -> ModelT:
        self.session.add(entity)
        self.session.flush()
        self.session.refresh(entity)
        return entity

    def soft_delete(
        self,
        record_id: str,
        organization_id: str,
        *,
        actor_id: str | None = None,
    ) -> ModelT:
        entity = self.get_by_id(record_id, organization_id)
        if hasattr(entity, "is_deleted"):
            entity.is_deleted = True
            entity.deleted_at = datetime.now(timezone.utc)
            if hasattr(entity, "deleted_by"):
                entity.deleted_by = actor_id
        else:
            self.session.delete(entity)
        self.session.flush()
        return entity
