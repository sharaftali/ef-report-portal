"""PDF export orchestration: single PDFs, ZIP bundles, filename utilities.

Design decisions
----------------
* PDFs are **generated on-demand** from the report's frozen ``snapshot_data``.
  This guarantees historical accuracy and avoids stale cached files.
* For the "both" export type, if SACS data is missing the required fields,
  a plain-text README explaining the issue is included in the ZIP so that
  the TCC PDF is still delivered.
* No temp files — all content lives in ``io.BytesIO`` buffers.
* One DB lookup per export call (report + client) shared across all generators.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.report import ReportStatus
from app.repositories.report_repository import ReportRepository
from app.services.report_service import ClientNotFoundError, ReportNotFoundError

logger = logging.getLogger(__name__)

ExportType = Literal["sacs", "tcc", "both"]


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class SacsDataMissingError(Exception):
    """Raised when SACS PDF cannot be generated because required fields are null."""

    def __init__(self, missing_fields: list[str]) -> None:
        self.missing_fields = missing_fields
        super().__init__(
            f"SACS PDF requires data for: {', '.join(missing_fields)}"
        )


# ---------------------------------------------------------------------------
# File utilities
# ---------------------------------------------------------------------------

def safe_filename_part(text: str, max_len: int = 40) -> str:
    """Convert arbitrary text to an ASCII-safe filename token.

    Examples:
        safe_filename_part("Jane & John Doe")  →  "Jane___John_Doe"
        safe_filename_part("  ")               →  "report"
    """
    cleaned = re.sub(r"[^\w]", "_", text.strip())
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned.strip("_")[:max_len] or "report"


def create_zip(files: list[tuple[str, bytes]]) -> bytes:
    """Bundle files into an in-memory ZIP archive (no temp files).

    Args:
        files: List of ``(filename, content_bytes)`` tuples.

    Returns:
        Deflated ZIP archive bytes.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for filename, data in files:
            zf.writestr(filename, data)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Core export function
# ---------------------------------------------------------------------------

def export_report(
    db: Session,
    report_id: UUID,
    export_type: ExportType,
) -> tuple[bytes, str, str]:
    """Generate a PDF (or ZIP) on demand and return it with metadata.

    Performs **one** report lookup and **one** client lookup, then passes the
    ORM objects directly to the generators to avoid redundant queries.

    Args:
        db:          Database session.
        report_id:   Target ``QuarterlyReport`` UUID.
        export_type: ``"sacs"``, ``"tcc"``, or ``"both"``.

    Returns:
        ``(content_bytes, filename, media_type)``

    Raises:
        ReportNotFoundError:   Report does not exist.
        ClientNotFoundError:   Client record missing (data integrity).
        SacsDataMissingError:  "sacs" or "both" requested but required fields
                               are null in the snapshot.  For "both", the error
                               is only raised when a single-type SACS export
                               is requested; for the ZIP variant a README is
                               included instead.
    """
    from app.services.pdf.sacs_generator import SacsGenerator, MissingPdfDataError
    from app.services.pdf.tcc_generator import TccGenerator

    report = ReportRepository(db).get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)

    client = db.get(Client, report.client_id)
    if client is None:
        raise ClientNotFoundError(report.client_id)

    safe_name  = safe_filename_part(f"{client.first_name}_{client.last_name}")
    quarter_tag = f"Q{report.report_quarter}_{report.report_year}"
    is_immutable = report.status == ReportStatus.completed

    # ----------------------------------------------------------------
    if export_type == "sacs":
        try:
            sacs_data = SacsGenerator.build_from_report(report, client)
        except MissingPdfDataError as exc:
            raise SacsDataMissingError(exc.missing_fields) from exc
        pdf = SacsGenerator.generate(sacs_data)
        filename = f"SACS_{safe_name}_{quarter_tag}.pdf"
        logger.info(
            "AUDIT EXPORT_SACS report_id=%s client_id=%s immutable=%s bytes=%d",
            report_id, client.id, is_immutable, len(pdf),
        )
        return pdf, filename, "application/pdf"

    # ----------------------------------------------------------------
    elif export_type == "tcc":
        tcc_data = TccGenerator.build_from_report(report, client)
        pdf = TccGenerator.generate(tcc_data)
        filename = f"TCC_{safe_name}_{quarter_tag}.pdf"
        logger.info(
            "AUDIT EXPORT_TCC report_id=%s client_id=%s immutable=%s bytes=%d",
            report_id, client.id, is_immutable, len(pdf),
        )
        return pdf, filename, "application/pdf"

    # ----------------------------------------------------------------
    else:  # "both"
        entries: list[tuple[str, bytes]] = []

        # Attempt SACS — include README on missing-data failure
        try:
            sacs_data = SacsGenerator.build_from_report(report, client)
            sacs_pdf  = SacsGenerator.generate(sacs_data)
            entries.append((f"SACS_{safe_name}_{quarter_tag}.pdf", sacs_pdf))
        except MissingPdfDataError as exc:
            readme = (
                f"SACS PDF could not be generated for {client.first_name} {client.last_name}.\n"
                f"Quarter: Q{report.report_quarter}/{report.report_year}\n\n"
                f"The following required fields have not been entered:\n"
                + "\n".join(f"  - {f}" for f in exc.missing_fields)
                + "\n\nEnter these values via the data-entry form and re-download.\n"
            )
            entries.append(("SACS_MISSING_DATA.txt", readme.encode()))
            logger.warning(
                "EXPORT_BOTH: SACS skipped for report %s — missing %s",
                report_id, exc.missing_fields,
            )

        # TCC always succeeds (missing values display as $0.00)
        tcc_data = TccGenerator.build_from_report(report, client)
        tcc_pdf  = TccGenerator.generate(tcc_data)
        entries.append((f"TCC_{safe_name}_{quarter_tag}.pdf", tcc_pdf))

        zip_bytes = create_zip(entries)
        filename  = f"Reports_{safe_name}_{quarter_tag}.zip"
        logger.info(
            "AUDIT EXPORT_BOTH report_id=%s client_id=%s immutable=%s zip_bytes=%d",
            report_id, client.id, is_immutable, len(zip_bytes),
        )
        return zip_bytes, filename, "application/zip"
