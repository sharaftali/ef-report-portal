"""Canva export module — stub implementation.

Full Canva API integration is planned for V2.
The endpoint is wired but returns 501 until ``CANVA_API_KEY`` is configured
and the API client code is written.

To implement in V2:
  1. Add ``CANVA_API_KEY`` to ``Settings`` (already done in config.py).
  2. Install the Canva API SDK or use ``httpx`` with OAuth2.
  3. Replace ``CanvaExporter.export_pdf`` with real API calls.
  4. Handle ``429 Too Many Requests`` from Canva with exponential back-off.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class CanvaNotConfiguredError(Exception):
    """Raised when Canva integration is not yet available."""


class CanvaExporter:
    """Canva design export — not yet implemented."""

    @staticmethod
    def export_pdf(pdf_bytes: bytes, design_name: str) -> str:
        """Upload a PDF to Canva and return the design URL.

        Args:
            pdf_bytes:   Raw PDF content to upload.
            design_name: Human-readable name for the Canva design.

        Returns:
            Canva design URL (``https://www.canva.com/design/...``).

        Raises:
            CanvaNotConfiguredError: Always — Canva integration is a V2 feature.
        """
        logger.info(
            "export-canva called for design=%r — not yet implemented (V2 feature)",
            design_name,
        )
        raise CanvaNotConfiguredError(
            "Canva export is not yet implemented. "
            "This feature is planned for V2. "
            "Contact support for updates."
        )
