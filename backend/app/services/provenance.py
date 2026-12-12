"""Provenance: where a response's data came from. Shared by every service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.providers.base import ProviderInfo


@dataclass(frozen=True, slots=True)
class SourceReport:
    """Provenance for one response: which source answered, how fresh it is, and any caveat."""

    provider: ProviderInfo
    retrieved_at: datetime | None
    is_stale: bool
    notice: str | None
    dataset_url: str | None
