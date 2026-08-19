"""Documents-hub schemas.

A normalized view over every downloadable customer PDF (reports, invoices,
quotes, punch lists), unioned by `document_service` and rendered as one list in
the portal. No `documents` table — rows are assembled on read. See
docs/scoping/documents-hub-2026-07-12.md.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from app.core.object_urls import SignedObjectUrl

DocumentKind = Literal["report", "invoice", "quote", "punch_list"]

# How the frontend fetches the PDF:
#   object_url -> `download_url` is a stored object-store URL; resolve via
#                 toPublicUrl and open directly (reports).
#   api_pdf    -> `download_url` is an /api/v1 route that renders on demand;
#                 bearer-auth blob-fetch it (invoices, quotes, punch lists).
DownloadKind = Literal["object_url", "api_pdf"]


class DocumentRow(BaseModel):
    kind: DocumentKind
    title: str
    date: datetime
    site_id: UUID | None = None
    site_name: str | None = None
    inspection_id: UUID | None = None
    status: str | None = None
    version: int | None = None
    download_url: SignedObjectUrl
    download_kind: DownloadKind


class DocumentList(BaseModel):
    items: list[DocumentRow]
    total: int
