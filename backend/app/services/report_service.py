"""Business logic for quarterly report data entry.

Snapshot data schema (stored in QuarterlyReport.snapshot_data JSON column):
{
  "version": 1,
  "sacs": {
    "inflow_amount": "8500.00",        # Decimal string — never float
    "outflow_amount": "4000.00",
    "private_reserve_balance": null,    # null until entered
    "schwab_investment_balance": null,
    "insurance_deductibles_total": null
  },
  "tcc": {
    "acc_<uuid>": null,                 # account balance — null until entered
    "liab_<uuid>": null                 # liability balance — null until entered
  },
  "field_metadata": {                   # frozen at draft creation — survives account deletion
    "acc_<uuid>": {
      "type": "account",
      "account_id": "<uuid>",
      "label": "Alice IRA (IRA · Retirement)",
      "account_type": "IRA",
      "account_category": "retirement",
      "belongs_to_client": "client1"
    },
    "liab_<uuid>": {
      "type": "liability",
      "liability_id": "<uuid>",
      "label": "Mortgage – First National Bank",
      "liability_type": "mortgage",
      "institution": "First National Bank"
    }
  }
}
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session, selectinload
from sqlalchemy import func, select

from app.core.report_config import (
    SACS_FIELDS,
    SACS_FIELD_IDS,
    account_field_id,
    liability_field_id,
    quarter_end_date,
    previous_quarter,
    current_quarter,
)
from app.models.account import AccountCategory
from app.models.client import Client
from app.models.report import QuarterlyReport, ReportStatus
from app.services.calculation_engine import (
    AccountBalance,
    CalculationEngine,
    FullReportData,
    LiabilityBalance,
    PrivateReserveInputs,
    SacsInput,
    coerce_decimal,
)
from app.repositories.report_repository import ReportRepository
from app.schemas.report import (
    BalanceSectionUpdate,
    PreviousQuarterValuesResponse,
    QuarterlyReportCreate,
    QuarterlyReportResponse,
    ReportFormField,
    ReportFormResponse,
    SubmitReportResponse,
    ValidationResponse,
)

logger = logging.getLogger(__name__)

_SNAPSHOT_VERSION = 1


# ---------------------------------------------------------------------------
# Domain exceptions — routes convert these to HTTP responses
# ---------------------------------------------------------------------------

class ReportNotFoundError(Exception):
    def __init__(self, report_id: UUID) -> None:
        self.report_id = report_id
        super().__init__(f"Report {report_id} not found")


class ReportAlreadyCompletedError(Exception):
    def __init__(self, report_id: UUID) -> None:
        self.report_id = report_id
        super().__init__(f"Report {report_id} is already submitted and cannot be modified")


class ClientNotFoundError(Exception):
    def __init__(self, client_id: UUID) -> None:
        self.client_id = client_id
        super().__init__(f"Client {client_id} not found")


class SacsGenerationError(Exception):
    """Raised when a SACS PDF cannot be generated due to missing snapshot data."""

    def __init__(self, missing_fields: list[str]) -> None:
        self.missing_fields = missing_fields
        super().__init__(
            f"Cannot generate SACS PDF — missing field(s): {', '.join(missing_fields)}"
        )


class SubmissionValidationError(Exception):
    def __init__(self, missing_fields: list[str]) -> None:
        self.missing_fields = missing_fields
        super().__init__(
            f"Cannot submit: {len(missing_fields)} required field(s) are empty: "
            + ", ".join(missing_fields)
        )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _to_str(val: Decimal | None) -> str | None:
    """Serialize Decimal to string for JSON storage; preserve None."""
    if val is None:
        return None
    return str(val)


def _load_client_with_relations(db: Session, client_id: UUID) -> Client:
    stmt = (
        select(Client)
        .where(Client.id == client_id)
        .options(
            selectinload(Client.accounts),
            selectinload(Client.liabilities),
        )
    )
    client = db.scalars(stmt).first()
    if client is None:
        raise ClientNotFoundError(client_id)
    return client


def _build_initial_snapshot(client: Client) -> dict:
    """Build a fresh snapshot_data dict with nulls for all fields."""
    snapshot: dict = {
        "version": _SNAPSHOT_VERSION,
        "sacs": {},
        "tcc": {},
        "field_metadata": {},
    }

    # SACS — apply client defaults where defined
    for field_def in SACS_FIELDS:
        default = None
        if field_def.client_default_attr:
            raw = getattr(client, field_def.client_default_attr, None)
            if raw is not None:
                default = str(raw)
        snapshot["sacs"][field_def.field_id] = default

    # TCC accounts
    for account in client.accounts:
        fid = account_field_id(account.id)
        snapshot["tcc"][fid] = None

        if account.account_category == AccountCategory.trust:
            label = f"{account.account_name} – Zillow/Market Value"
        else:
            label = f"{account.account_name} ({account.account_type.value})"

        snapshot["field_metadata"][fid] = {
            "type": "account",
            "account_id": str(account.id),
            "account_name": account.account_name,
            "label": label,
            "account_type": account.account_type.value,
            "account_category": account.account_category.value,
            "belongs_to_client": account.belongs_to_client.value,
            # Stored at snapshot-creation time so TCC PDF doesn't need a DB round-trip
            "last_four": account.last_four,
            "cash_balance": str(account.cash_balance) if account.cash_balance is not None else None,
        }

    # TCC liabilities
    for liability in client.liabilities:
        fid = liability_field_id(liability.id)
        snapshot["tcc"][fid] = None

        institution_suffix = f" – {liability.institution}" if liability.institution else ""
        label = (
            liability.liability_type.value.replace("_", " ").title()
            + institution_suffix
        )

        snapshot["field_metadata"][fid] = {
            "type": "liability",
            "liability_id": str(liability.id),
            "label": label,
            "liability_type": liability.liability_type.value,
            "institution": liability.institution,
            "interest_rate": str(liability.interest_rate) if liability.interest_rate is not None else None,
        }

    return snapshot


def _merge_balances(snapshot: dict, sacs: dict, tcc: dict) -> dict:
    """Apply user-supplied balance updates onto a snapshot dict (mutates a copy)."""
    import copy
    snapshot = copy.deepcopy(snapshot)

    current_sacs = snapshot.get("sacs", {})
    for field_id, value in sacs.items():
        if field_id not in current_sacs:
            raise ValueError(f"Unknown SACS field '{field_id}'. Valid: {sorted(SACS_FIELD_IDS)}")
        current_sacs[field_id] = _to_str(value)
    snapshot["sacs"] = current_sacs

    current_tcc = snapshot.get("tcc", {})
    for field_id, value in tcc.items():
        if field_id not in current_tcc:
            valid_sample = sorted(current_tcc)[:5]
            raise ValueError(
                f"Unknown TCC field '{field_id}'. "
                f"Valid field sample: {valid_sample}"
            )
        current_tcc[field_id] = _to_str(value)
    snapshot["tcc"] = current_tcc

    return snapshot


def _require_draft(report: QuarterlyReport) -> None:
    if report.status == ReportStatus.completed:
        raise ReportAlreadyCompletedError(report.id)


def _snapshot_to_engine_input(
    snapshot: dict, client_monthly_budget: Decimal
) -> FullReportData:
    """Convert a stored snapshot_data dict into a typed FullReportData for the engine.

    Trust accounts (account_category="trust") are summed into trust_value; all
    other accounts go into the accounts list.  Null TCC values become 0.00 for
    the purposes of calculation (the field_status check is handled separately).
    """
    sacs_raw = snapshot.get("sacs", {})
    tcc = snapshot.get("tcc", {})
    field_metadata = snapshot.get("field_metadata", {})

    accounts: list[AccountBalance] = []
    trust_value = Decimal(0)
    liabilities: list[LiabilityBalance] = []

    for fid, raw in tcc.items():
        meta = field_metadata.get(fid, {})
        amount = coerce_decimal(raw, fid)

        if meta.get("type") == "account":
            cat = meta.get("account_category", "non_retirement")
            owner = meta.get("belongs_to_client", "joint")
            if cat == "trust":
                trust_value += amount
            else:
                accounts.append(
                    AccountBalance(
                        balance=amount,
                        category=cat,
                        belongs_to_client=owner,
                    )
                )
        elif meta.get("type") == "liability":
            liabilities.append(
                LiabilityBalance(
                    balance=amount,
                    label=meta.get("label", fid),
                )
            )

    return FullReportData(
        sacs=SacsInput(
            inflow=coerce_decimal(sacs_raw.get("inflow_amount"), "inflow_amount"),
            outflow=coerce_decimal(sacs_raw.get("outflow_amount"), "outflow_amount"),
        ),
        private_reserve_inputs=PrivateReserveInputs(
            monthly_expenses=client_monthly_budget,
            insurance_deductibles=coerce_decimal(
                sacs_raw.get("insurance_deductibles_total"), "insurance_deductibles_total"
            ),
        ),
        accounts=accounts,
        trust_value=trust_value,
        liabilities=liabilities,
    )


# ---------------------------------------------------------------------------
# Service functions
# ---------------------------------------------------------------------------

def generate_report_form(
    db: Session, client_id: UUID, report_quarter: int, report_year: int
) -> ReportFormResponse:
    """Return a structured form definition pre-filled from client data and last quarter."""
    client = _load_client_with_relations(db, client_id)

    # Fetch previous quarter values for pre-fill hints
    prev_year, prev_q = previous_quarter(report_year, report_quarter)
    repo = ReportRepository(db)
    prev_report = repo.get_by_quarter(client_id, prev_year, prev_q)
    prev_sacs: dict = {}
    prev_tcc: dict = {}
    if prev_report and prev_report.snapshot_data:
        prev_sacs = prev_report.snapshot_data.get("sacs", {})
        prev_tcc = prev_report.snapshot_data.get("tcc", {})

    # Build SACS form fields
    sacs_fields: list[ReportFormField] = []
    for field_def in SACS_FIELDS:
        default_val = None
        if field_def.client_default_attr:
            raw = getattr(client, field_def.client_default_attr, None)
            if raw is not None:
                default_val = str(raw)

        prev_raw = prev_sacs.get(field_def.field_id)

        sacs_fields.append(
            ReportFormField(
                field_id=field_def.field_id,
                label=field_def.label,
                section="sacs",
                is_required=field_def.is_required,
                input_type=field_def.input_type.value,
                last_known_value=str(prev_raw) if prev_raw is not None else None,
                default_value=default_val,
            )
        )

    # Build TCC form fields — accounts first, then liabilities
    tcc_fields: list[ReportFormField] = []

    for account in client.accounts:
        fid = account_field_id(account.id)
        prev_raw = prev_tcc.get(fid)

        if account.account_category == AccountCategory.trust:
            label = f"{account.account_name} – Zillow/Market Value"
        else:
            label = f"{account.account_name} ({account.account_type.value})"

        tcc_fields.append(
            ReportFormField(
                field_id=fid,
                label=label,
                section="tcc",
                is_required=True,
                input_type="currency",
                last_known_value=str(prev_raw) if prev_raw is not None else None,
            )
        )

    for liability in client.liabilities:
        fid = liability_field_id(liability.id)
        prev_raw = prev_tcc.get(fid)
        institution_suffix = f" – {liability.institution}" if liability.institution else ""
        label = (
            liability.liability_type.value.replace("_", " ").title() + institution_suffix
        )

        tcc_fields.append(
            ReportFormField(
                field_id=fid,
                label=label,
                section="tcc",
                is_required=True,
                input_type="currency",
                last_known_value=str(prev_raw) if prev_raw is not None else None,
            )
        )

    return ReportFormResponse(
        client_id=client_id,
        client_name=f"{client.first_name} {client.last_name}",
        suggested_quarter=report_quarter,
        suggested_year=report_year,
        sacs_fields=sacs_fields,
        tcc_fields=tcc_fields,
    )


def get_previous_quarter_values(
    db: Session, client_id: UUID
) -> PreviousQuarterValuesResponse:
    """Return snapshot balances from the most recent completed report."""
    client = db.get(Client, client_id)
    if client is None:
        raise ClientNotFoundError(client_id)

    latest = ReportRepository(db).get_latest_completed(client_id)
    if latest is None or not latest.snapshot_data:
        return PreviousQuarterValuesResponse(client_id=client_id)

    sd = latest.snapshot_data
    return PreviousQuarterValuesResponse(
        client_id=client_id,
        source_report_id=latest.id,
        source_quarter=latest.report_quarter,
        source_year=latest.report_year,
        sacs=sd.get("sacs", {}),
        tcc=sd.get("tcc", {}),
    )


def create_report_draft(
    db: Session, client_id: UUID, data: QuarterlyReportCreate
) -> QuarterlyReportResponse:
    """Create a new draft report; initialize snapshot_data from client accounts/liabilities."""
    client = _load_client_with_relations(db, client_id)
    snapshot = _build_initial_snapshot(client)

    # Apply any balances provided in the request body
    if data.sacs or data.tcc:
        snapshot = _merge_balances(snapshot, data.sacs, data.tcc)

    report = QuarterlyReport(
        client_id=client_id,
        report_date=quarter_end_date(data.report_year, data.report_quarter),
        report_quarter=data.report_quarter,
        report_year=data.report_year,
        status=ReportStatus.draft,
        snapshot_data=snapshot,
    )

    created = ReportRepository(db).create(report)
    logger.info(
        "Draft report created: id=%s client=%s Q%d/%d",
        created.id, client_id, data.report_quarter, data.report_year,
    )
    return QuarterlyReportResponse.model_validate(created)


def update_report_balances(
    db: Session, report_id: UUID, data: BalanceSectionUpdate
) -> QuarterlyReportResponse:
    """Merge updated balances into an existing draft report's snapshot_data."""
    repo = ReportRepository(db)
    report = repo.get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)
    _require_draft(report)

    updated_snapshot = _merge_balances(
        report.snapshot_data or {}, data.sacs, data.tcc
    )

    # Reassign to trigger SQLAlchemy change detection on the JSON column
    report.snapshot_data = updated_snapshot
    db.flush()
    db.refresh(report)

    logger.info(
        "Balances updated: report=%s sacs_keys=%s tcc_keys=%s",
        report_id, sorted(data.sacs), sorted(data.tcc),
    )
    return QuarterlyReportResponse.model_validate(report)


def get_validation_status(db: Session, report_id: UUID) -> ValidationResponse:
    """Check field completeness and compute all derived financial values."""
    report = ReportRepository(db).get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)

    sd = report.snapshot_data or {}
    sacs = sd.get("sacs", {})
    tcc = sd.get("tcc", {})
    field_metadata = sd.get("field_metadata", {})

    missing: list[str] = []
    field_statuses: dict[str, bool] = {}

    # SACS field check
    for field_def in SACS_FIELDS:
        if not field_def.is_required:
            continue
        val = sacs.get(field_def.field_id)
        complete = val is not None
        field_statuses[field_def.field_id] = complete
        if not complete:
            missing.append(field_def.field_id)

    # TCC field check — all fields in the snapshot are required
    for fid, val in tcc.items():
        complete = val is not None
        field_statuses[fid] = complete
        if not complete:
            missing.append(fid)

    # --- Delegate all arithmetic to the CalculationEngine ---
    client = db.get(Client, report.client_id)
    budget = client.monthly_expense_budget if client else Decimal(0)

    engine_input = _snapshot_to_engine_input(sd, budget)
    calc = CalculationEngine.calculate_all(engine_input)

    calculated_values = {
        "excess": str(calc.excess),
        "private_reserve_target": str(calc.private_reserve_target),
        "client1_retirement_total": str(calc.client1_retirement_total),
        "client2_retirement_total": str(calc.client2_retirement_total),
        "non_retirement_total": str(calc.non_retirement_total),
        "trust_total": str(calc.trust_total),
        "grand_total_net_worth": str(calc.grand_total_net_worth),
        "liabilities_total": str(calc.liabilities_total),
        "net_worth_minus_liabilities": str(calc.net_worth_minus_liabilities),
    }

    return ValidationResponse(
        report_id=report.id,
        report_status=report.status.value,
        is_complete=len(missing) == 0,
        missing_required_fields=missing,
        field_statuses=field_statuses,
        calculated_values=calculated_values,
    )


def submit_report(db: Session, report_id: UUID) -> SubmitReportResponse:
    """Finalize a draft report after validating all required fields are filled."""
    repo = ReportRepository(db)
    report = repo.get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)
    _require_draft(report)

    # Full validation — raises SubmissionValidationError if incomplete
    validation = get_validation_status(db, report_id)
    if not validation.is_complete:
        raise SubmissionValidationError(validation.missing_required_fields)

    report.status = ReportStatus.completed
    db.flush()
    db.refresh(report)

    # Structured audit log entry
    logger.info(
        "AUDIT SUBMIT report_id=%s client_id=%s quarter=Q%d/%d "
        "fields_count=%d submitted_utc=%s",
        report.id,
        report.client_id,
        report.report_quarter,
        report.report_year,
        len(validation.field_statuses),
        datetime.now(timezone.utc).isoformat(),
    )

    return SubmitReportResponse.model_validate(report)


def generate_sacs_pdf(db: Session, report_id: UUID) -> bytes:
    """Load a report and its client, validate SACS data, and generate a PDF.

    Args:
        db:        Database session.
        report_id: UUID of the target QuarterlyReport.

    Returns:
        PDF bytes ready to stream as ``application/pdf``.

    Raises:
        ReportNotFoundError:  Report does not exist.
        ClientNotFoundError:  Associated client row is missing (data integrity issue).
        SacsGenerationError:  Required SACS snapshot fields are null.
    """
    from app.services.pdf.sacs_generator import SacsGenerator, MissingPdfDataError

    report = ReportRepository(db).get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)

    client = db.get(Client, report.client_id)
    if client is None:
        raise ClientNotFoundError(report.client_id)

    try:
        sacs_data = SacsGenerator.build_from_report(report, client)
    except MissingPdfDataError as exc:
        raise SacsGenerationError(exc.missing_fields) from exc

    pdf_bytes = SacsGenerator.generate(sacs_data)

    logger.info(
        "AUDIT PDF_SACS report_id=%s client_id=%s quarter=Q%d/%d bytes=%d",
        report_id, report.client_id,
        report.report_quarter, report.report_year,
        len(pdf_bytes),
    )
    return pdf_bytes


def generate_tcc_pdf(db: Session, report_id: UUID) -> bytes:
    """Load a report and client, build TccData, generate and return TCC PDF bytes.

    Unlike SACS, the TCC PDF always generates even when balances are missing —
    null values are displayed as $0.00.

    Raises:
        ReportNotFoundError:  Report does not exist.
        ClientNotFoundError:  Associated client row is missing.
    """
    from app.services.pdf.tcc_generator import TccGenerator

    report = ReportRepository(db).get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)

    client = db.get(Client, report.client_id)
    if client is None:
        raise ClientNotFoundError(report.client_id)

    tcc_data = TccGenerator.build_from_report(report, client)
    pdf_bytes = TccGenerator.generate(tcc_data)

    logger.info(
        "AUDIT PDF_TCC report_id=%s client_id=%s quarter=Q%d/%d "
        "ret_c1=%d ret_c2=%d non_ret=%d trusts=%d liabilities=%d bytes=%d",
        report_id, report.client_id,
        report.report_quarter, report.report_year,
        len(tcc_data.retirement_c1), len(tcc_data.retirement_c2),
        len(tcc_data.non_retirement), len(tcc_data.trusts),
        len(tcc_data.liabilities), len(pdf_bytes),
    )
    return pdf_bytes


def get_client_reports(
    db: Session, client_id: UUID, page: int, per_page: int
) -> dict:
    """Return a paginated report history for a single client, newest first.

    Raises:
        ClientNotFoundError: Client does not exist.
    """
    from app.schemas.report import ReportListItem, ReportListResponse

    client = db.get(Client, client_id)
    if client is None:
        raise ClientNotFoundError(client_id)

    total: int = db.scalar(
        select(func.count()).where(QuarterlyReport.client_id == client_id)
    ) or 0

    offset = (page - 1) * per_page
    reports = list(db.scalars(
        select(QuarterlyReport)
        .where(QuarterlyReport.client_id == client_id)
        .order_by(QuarterlyReport.report_year.desc(), QuarterlyReport.report_quarter.desc())
        .offset(offset)
        .limit(per_page)
    ))

    total_pages = max(1, (total + per_page - 1) // per_page)

    items = [
        ReportListItem(
            id=r.id,
            report_quarter=r.report_quarter,
            report_year=r.report_year,
            report_date=r.report_date,
            status=r.status.value,
            created_at=r.created_at,
            download_sacs_url=f"/api/quarterly-reports/{r.id}/download?report_type=sacs",
            download_tcc_url=f"/api/quarterly-reports/{r.id}/download?report_type=tcc",
            download_both_url=f"/api/quarterly-reports/{r.id}/download?report_type=both",
        )
        for r in reports
    ]

    return ReportListResponse(
        data=items,
        meta={
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": page > 1,
        },
    )


def delete_report(db: Session, report_id: UUID) -> None:
    """Hard-delete a draft report.

    Completed reports cannot be deleted to preserve the audit trail.

    Raises:
        ReportNotFoundError:         Report does not exist.
        ReportAlreadyCompletedError: Cannot delete a submitted report.
    """
    report = ReportRepository(db).get_by_id(report_id)
    if report is None:
        raise ReportNotFoundError(report_id)
    if report.status == ReportStatus.completed:
        raise ReportAlreadyCompletedError(report_id)

    ReportRepository(db).delete(report)
    logger.info("Deleted draft report %s (client %s)", report_id, report.client_id)
