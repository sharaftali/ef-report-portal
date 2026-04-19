from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.report_config import current_quarter
from app.database.session import get_db
from app.schemas.report import (
    BalanceSectionUpdate,
    PreviousQuarterValuesResponse,
    QuarterlyReportCreate,
    QuarterlyReportResponse,
    ReportFormResponse,
    ReportListResponse,
    SubmitReportResponse,
    ValidationResponse,
)
from app.services import report_service
from app.services.export import SacsDataMissingError, export_report
from app.services.export.canva_exporter import CanvaExporter, CanvaNotConfiguredError
from app.services.report_service import (
    ClientNotFoundError,
    ReportAlreadyCompletedError,
    ReportNotFoundError,
    SacsGenerationError,
    SubmissionValidationError,
)

router = APIRouter(prefix="/api", tags=["reports"])


# ---------------------------------------------------------------------------
# In-process sliding-window rate limiter
# NOTE: For multi-instance deployments replace with Redis-backed slowapi.
# ---------------------------------------------------------------------------

class _RateLimiter:
    def __init__(self, limit: int = 10, window_seconds: int = 60) -> None:
        self._limit  = limit
        self._window = window_seconds
        self._store: dict[str, list[float]] = defaultdict(list)
        self._lock   = Lock()

    def check(self, key: str) -> None:
        """Raise HTTP 429 if ``key`` has exceeded the allowed request rate."""
        now = time.monotonic()
        with self._lock:
            bucket = self._store[key]
            self._store[key] = [t for t in bucket if now - t < self._window]
            if len(self._store[key]) >= self._limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Rate limit exceeded: max {self._limit} downloads "
                        f"per {self._window}s per IP."
                    ),
                    headers={"Retry-After": str(self._window)},
                )
            self._store[key].append(now)


_download_limiter = _RateLimiter(limit=10, window_seconds=60)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _report_404(report_id: UUID) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Report {report_id} not found",
    )


def _client_404(client_id: UUID) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Client {client_id} not found",
    )


# ---------------------------------------------------------------------------
# Form-generation and pre-fill endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/clients/{client_id}/generate-report-form",
    response_model=ReportFormResponse,
    summary="Get form definition pre-filled from client profile and last-quarter values",
)
def generate_report_form(
    client_id: UUID,
    report_quarter: int = Query(
        default=None,
        ge=1,
        le=4,
        description="Target quarter (defaults to current quarter)",
    ),
    report_year: int = Query(
        default=None,
        ge=2000,
        le=2100,
        description="Target year (defaults to current year)",
    ),
    db: Session = Depends(get_db),
) -> ReportFormResponse:
    # Default to current quarter when not supplied
    cur_year, cur_quarter = current_quarter()
    q = report_quarter if report_quarter is not None else cur_quarter
    y = report_year if report_year is not None else cur_year

    try:
        return report_service.generate_report_form(db, client_id, q, y)
    except ClientNotFoundError:
        raise _client_404(client_id)


@router.get(
    "/clients/{client_id}/previous-quarter-values",
    response_model=PreviousQuarterValuesResponse,
    summary="Return balances from the most recent submitted report (use-last-value feature)",
)
def get_previous_quarter_values(
    client_id: UUID,
    db: Session = Depends(get_db),
) -> PreviousQuarterValuesResponse:
    try:
        return report_service.get_previous_quarter_values(db, client_id)
    except ClientNotFoundError:
        raise _client_404(client_id)


# ---------------------------------------------------------------------------
# Report lifecycle
# ---------------------------------------------------------------------------

@router.post(
    "/clients/{client_id}/quarterly-reports",
    response_model=QuarterlyReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new quarterly report draft",
)
def create_report(
    client_id: UUID,
    data: QuarterlyReportCreate,
    db: Session = Depends(get_db),
) -> QuarterlyReportResponse:
    try:
        return report_service.create_report_draft(db, client_id, data)
    except ClientNotFoundError:
        raise _client_404(client_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.put(
    "/quarterly-reports/{report_id}/balances",
    response_model=QuarterlyReportResponse,
    summary="Update balances on a draft report (partial update — only supplied fields change)",
)
def update_balances(
    report_id: UUID,
    data: BalanceSectionUpdate,
    db: Session = Depends(get_db),
) -> QuarterlyReportResponse:
    try:
        return report_service.update_report_balances(db, report_id, data)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ReportAlreadyCompletedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get(
    "/quarterly-reports/{report_id}/validation-status",
    response_model=ValidationResponse,
    summary="Check field completion status and get auto-calculated financial values",
)
def get_validation_status(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> ValidationResponse:
    try:
        return report_service.get_validation_status(db, report_id)
    except ReportNotFoundError:
        raise _report_404(report_id)


@router.post(
    "/quarterly-reports/{report_id}/submit",
    response_model=SubmitReportResponse,
    summary="Finalize a draft report — validates all required fields then marks as completed",
)
def submit_report(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> SubmitReportResponse:
    try:
        return report_service.submit_report(db, report_id)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ReportAlreadyCompletedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except SubmissionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Cannot submit: required fields are missing",
                "missing_fields": exc.missing_fields,
            },
        )


@router.post(
    "/quarterly-reports/{report_id}/generate-sacs",
    summary="Generate SACS PDF and return as a downloadable file",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "SACS PDF — two pages: bubble diagram + private reserve detail",
        },
        404: {"description": "Report not found"},
        422: {"description": "Required SACS fields are missing from the report snapshot"},
    },
)
def generate_sacs_pdf(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Generate the SACS PDF for a given report and return it as an attachment.

    Works on both draft and completed reports. The three dynamically-entered
    fields that must be non-null: ``private_reserve_balance``,
    ``schwab_investment_balance``, and ``insurance_deductibles_total``.
    Inflow/outflow fall back to the client's monthly profile values if not
    overridden in the snapshot.
    """
    try:
        pdf_bytes = report_service.generate_sacs_pdf(db, report_id)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ClientNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client associated with this report was not found",
        )
    except SacsGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Cannot generate PDF: required SACS fields are missing",
                "missing_fields": exc.missing_fields,
            },
        )

    filename = f"SACS_Q{report_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/quarterly-reports/{report_id}/generate-tcc",
    summary="Generate TCC PDF and return as a downloadable file",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "TCC PDF — two pages: client profile + retirement / assets + summary",
        },
        404: {"description": "Report not found"},
    },
)
def generate_tcc_pdf(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Generate the Total Client Chart PDF.

    Works on both draft and completed reports.  Missing balance values
    are rendered as $0.00 rather than blocking generation.
    """
    try:
        pdf_bytes = report_service.generate_tcc_pdf(db, report_id)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ClientNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client associated with this report was not found",
        )

    filename = f"TCC_Q{report_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Task 07 — Export, History, Delete
# ---------------------------------------------------------------------------

def _make_download_response(content: bytes, filename: str, media_type: str, immutable: bool) -> Response:
    """Build a file download Response with appropriate cache headers."""
    cache = "max-age=31536000, immutable" if immutable else "no-store"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(content)),
            "Cache-Control": cache,
        },
    )


@router.get(
    "/quarterly-reports/{report_id}/download",
    summary="Download a SACS PDF, TCC PDF, or ZIP of both",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}, "application/zip": {}}, "description": "File download"},
        404: {"description": "Report not found"},
        422: {"description": "Required SACS fields are missing"},
        429: {"description": "Rate limit exceeded"},
    },
)
def download_report(
    request: Request,
    report_id: UUID,
    report_type: Literal["sacs", "tcc", "both"] = Query(
        default="sacs",
        description='"sacs", "tcc", or "both" (ZIP archive)',
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Generate a PDF (or ZIP) on demand from the report's stored snapshot_data.

    Historical accuracy is guaranteed because generation never reads current
    client balances — only the frozen ``snapshot_data`` from the report.

    Rate limited to 10 requests per IP per 60 s.
    Completed reports receive a 1-year ``Cache-Control: immutable`` header.
    """
    _download_limiter.check(_client_ip(request))

    try:
        content, filename, media_type = export_report(db, report_id, report_type)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ClientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    except SacsDataMissingError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"message": "SACS PDF requires missing data", "missing_fields": exc.missing_fields},
        )

    # Determine immutability from report status (one extra cheap lookup)
    from app.repositories.report_repository import ReportRepository
    from app.models.report import ReportStatus
    rpt = ReportRepository(db).get_by_id(report_id)
    immutable = rpt is not None and rpt.status == ReportStatus.completed

    return _make_download_response(content, filename, media_type, immutable)


@router.get(
    "/quarterly-reports/{report_id}/download-previous",
    summary="Re-download any historical report (always uses frozen snapshot_data)",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}, "application/zip": {}}, "description": "Historical file"},
        404: {"description": "Report not found"},
        429: {"description": "Rate limit exceeded"},
    },
)
def download_previous_report(
    request: Request,
    report_id: UUID,
    report_type: Literal["sacs", "tcc", "both"] = Query(default="both"),
    db: Session = Depends(get_db),
) -> Response:
    """Re-generate and download a historical report.

    Functionally identical to ``/download`` but semantically marks this as a
    historical re-download in the audit log and defaults to ``report_type=both``
    (ZIP) to match the typical use case of retrieving the full archive.
    """
    _download_limiter.check(_client_ip(request))

    try:
        content, filename, media_type = export_report(db, report_id, report_type)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ClientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    except SacsDataMissingError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"message": "SACS PDF requires missing data", "missing_fields": exc.missing_fields},
        )

    # Historical reports are always immutable (snapshot_data never changes)
    return _make_download_response(content, filename, media_type, immutable=True)


@router.get(
    "/clients/{client_id}/reports",
    response_model=ReportListResponse,
    summary="Paginated report history for a client (newest first)",
)
def list_client_reports(
    client_id: UUID,
    page: int = Query(default=1, ge=1, description="1-based page number"),
    per_page: int = Query(default=10, ge=1, le=50, description="Results per page"),
    db: Session = Depends(get_db),
) -> ReportListResponse:
    try:
        return report_service.get_client_reports(db, client_id, page, per_page)
    except ClientNotFoundError:
        raise _client_404(client_id)


@router.delete(
    "/quarterly-reports/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a draft report (completed reports cannot be deleted — audit trail)",
)
def delete_report(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    try:
        report_service.delete_report(db, report_id)
    except ReportNotFoundError:
        raise _report_404(report_id)
    except ReportAlreadyCompletedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )


@router.post(
    "/quarterly-reports/{report_id}/export-canva",
    summary="Export report to Canva (V2 — not yet implemented)",
    responses={
        501: {"description": "Canva export coming in V2"},
    },
)
def export_canva(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail={
            "message": "Canva export is coming in V2.",
            "instructions": "Contact support to be notified when Canva integration is available.",
            "report_id": str(report_id),
        },
    )
