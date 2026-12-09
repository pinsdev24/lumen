"""REST endpoints for binary payloads. Everything else goes through GraphQL.

Uploads use plain multipart/form-data rather than the GraphQL multipart spec: it works
with any HTTP client (curl, fetch), needs no CSRF exception on the GraphQL route, and
the response hands back ids that the client then follows over GraphQL.
"""

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.graphql.context import AppResources
from app.db.models import Document
from app.services.documents import ingest
from app.services.storage import InvalidUpload, store_pdf

router = APIRouter(prefix="/api")


class UploadResponse(BaseModel):
    """What an upload returns: the document, its new run, and whether the PDF was already known."""

    document_id: uuid.UUID
    run_id: uuid.UUID
    duplicate: bool


def _resources(request: Request) -> AppResources:
    resources: AppResources = request.app.state.resources
    return resources


@router.post("/documents", status_code=201)
async def upload_document(request: Request, file: UploadFile) -> UploadResponse:
    """Store an uploaded PDF and queue a pipeline run for it.

    Uploads go through REST rather than GraphQL because multipart file uploads are not
    part of the GraphQL spec, and a plain `curl -F` works from any shell."""
    resources = _resources(request)
    settings = resources.settings
    if resources.sessions is None or resources.queue is None:
        raise HTTPException(503, "The database or job queue is not available.")
    try:
        sha, _path = await asyncio.to_thread(
            store_pdf, file.file, Path(settings.storage_dir), settings.max_upload_mb * 1_000_000
        )
    except InvalidUpload as exc:
        raise HTTPException(422, str(exc)) from exc
    filename = Path(file.filename or "document.pdf").name
    async with resources.sessions() as session:
        result = await ingest(session, resources.queue, settings, filename, sha)
    return UploadResponse(
        document_id=result.document_id, run_id=result.run_id, duplicate=result.duplicate
    )


@router.get("/documents/{document_id}/file")
async def document_file(request: Request, document_id: uuid.UUID) -> FileResponse:
    """Serve a document's original PDF, which the browser renders with pdf.js."""
    resources = _resources(request)
    if resources.sessions is None:
        raise HTTPException(503, "The database is not available.")
    async with resources.sessions() as session:
        document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(404, "Document not found.")
    path = Path(resources.settings.storage_dir) / f"{document.sha256}.pdf"
    return FileResponse(path, media_type="application/pdf", filename=document.filename)
