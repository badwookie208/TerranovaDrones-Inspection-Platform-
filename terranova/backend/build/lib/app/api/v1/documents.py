"""Documents-hub endpoint.

One normalized list of every downloadable customer PDF (reports, invoices,
quotes, punch lists), org-scoped. A read/consume surface — any authenticated
org member may list their documents (not gated by the write-role rules). See
app/services/document_service.py.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.document import DocumentKind, DocumentList
from app.services import document_service, org_access, site_access

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=DocumentList)
async def list_documents(
    kind: DocumentKind | None = Query(
        None, description="Filter to one document type; omit for all."
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DocumentList:
    org_ids = await org_access.accessible_org_ids(session, user)
    visible = await site_access.visible_site_ids(session, user)
    items = await document_service.list_documents(
        session, org_ids, visible, kind=kind
    )
    return DocumentList(items=items, total=len(items))
