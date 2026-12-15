"""Reusable pagination parameters and generic response envelopes."""

from __future__ import annotations

import math
from typing import Generic, Sequence, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageParams(BaseModel):
    """Query pagination parameters bounded for safe API queries."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class PageMeta(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_previous: bool


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    meta: PageMeta


def build_page_meta(*, page: int, page_size: int, total_items: int) -> PageMeta:
    """Compute pagination metadata from page, size, and total item count."""
    total_pages = max(1, math.ceil(total_items / page_size)) if total_items > 0 else 1
    return PageMeta(
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_previous=page > 1,
    )


def paginate_sequence(items: Sequence[T], params: PageParams) -> PaginatedResponse[T]:
    """Slice an in-memory sequence into a PaginatedResponse."""
    total_items = len(items)
    sliced = list(items[params.offset : params.offset + params.page_size])
    return PaginatedResponse(
        items=sliced,
        meta=build_page_meta(
            page=params.page,
            page_size=params.page_size,
            total_items=total_items,
        ),
    )
