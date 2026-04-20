"""Standalone arithmetic engine for quarterly financial report calculations.

This module has **no FastAPI, SQLAlchemy, or database dependencies** — it can
be imported from unit tests, scripts, or CLI tools with no side effects.

Design principles
-----------------
* All inputs and outputs are ``Decimal``.  Float is never used.
* Every currency result is quantized to 2 decimal places with ROUND_HALF_UP.
* ``None`` inputs are treated as ``Decimal("0.00")`` with a DEBUG log.
* Negative balances on accounts or liabilities raise ``InvalidInputError``.
* All methods are pure functions (no mutation of inputs, no I/O).
* Methods are ``@staticmethod``; ``calculate_all`` is a ``@classmethod`` so
  it can call siblings via ``cls.method()``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Precision constants — never change; these are part of the financial contract
# ---------------------------------------------------------------------------
_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")
_SIX = Decimal("6")


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class CalculationError(Exception):
    """Raised when a mathematical operation cannot produce a valid result."""


class InvalidInputError(CalculationError):
    """Raised when an input value is outside its acceptable domain.

    Examples: negative balance, non-numeric string, NaN, Infinity.
    """


# ---------------------------------------------------------------------------
# Module-level helpers (reusable in tests without instantiating the class)
# ---------------------------------------------------------------------------

def coerce_decimal(val: object, field: str = "value") -> Decimal:
    """Convert any scalar to Decimal; return ``Decimal("0.00")`` for None.

    Args:
        val:   The value to coerce.  Accepts None, str, int, float, Decimal.
        field: Human-readable name used in error messages.

    Returns:
        A finite Decimal.

    Raises:
        InvalidInputError: If the value cannot be parsed or is non-finite
            (NaN, Infinity).

    Examples:
        >>> coerce_decimal(None)
        Decimal('0.00')
        >>> coerce_decimal("8500.50")
        Decimal('8500.50')
        >>> coerce_decimal(1234)
        Decimal('1234')
    """
    if val is None:
        logger.debug("coerce_decimal: %s is None — substituting 0.00", field)
        return _ZERO
    if isinstance(val, Decimal):
        if not val.is_finite():
            raise InvalidInputError(f"{field} must be finite, got {val}")
        return val
    try:
        result = Decimal(str(val))
    except InvalidOperation as exc:
        raise InvalidInputError(
            f"Cannot convert {field}={val!r} to Decimal: {exc}"
        ) from exc
    if not result.is_finite():
        raise InvalidInputError(f"{field} must be finite, got {result}")
    return result


def quantize_currency(value: Decimal) -> Decimal:
    """Round to 2 decimal places using ROUND_HALF_UP.

    Examples:
        >>> quantize_currency(Decimal("1.005"))
        Decimal('1.01')
        >>> quantize_currency(Decimal("1.004"))
        Decimal('1.00')
        >>> quantize_currency(Decimal("-1.005"))
        Decimal('-1.01')   # ROUND_HALF_UP ties go away from zero
    """
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _check_non_negative(value: Decimal, field: str) -> None:
    if value < _ZERO:
        raise InvalidInputError(f"{field} cannot be negative (got {value})")


# ---------------------------------------------------------------------------
# I/O Pydantic models
# ---------------------------------------------------------------------------

class SacsInput(BaseModel):
    """SACS section: monthly income and expense figures."""

    inflow: Decimal = Field(
        default=_ZERO,
        description="Monthly gross inflow (salary, pension, etc.)",
    )
    outflow: Decimal = Field(
        default=_ZERO,
        description="Monthly expense budget",
    )

    @field_validator("inflow", "outflow", mode="before")
    @classmethod
    def _coerce(cls, v: object) -> Decimal:
        return coerce_decimal(v, "SacsInput field")

    @model_validator(mode="after")
    def _validate(self) -> SacsInput:
        _check_non_negative(self.inflow, "inflow")
        _check_non_negative(self.outflow, "outflow")
        return self


class SacsOutput(BaseModel):
    """Result of the SACS cash-flow calculation."""

    excess: Decimal
    is_negative_cash_flow: bool = False


class PrivateReserveInputs(BaseModel):
    """Inputs for the 6-month private reserve target formula."""

    monthly_expenses: Decimal = Field(
        ...,
        description="Client's monthly expense budget (maps to Client.monthly_expense_budget)",
    )
    insurance_deductibles: Decimal = Field(
        default=_ZERO,
        description="Total annual insurance deductibles reported this quarter",
    )

    @field_validator("monthly_expenses", "insurance_deductibles", mode="before")
    @classmethod
    def _coerce(cls, v: object) -> Decimal:
        return coerce_decimal(v, "PrivateReserveInputs field")

    @model_validator(mode="after")
    def _validate(self) -> PrivateReserveInputs:
        _check_non_negative(self.monthly_expenses, "monthly_expenses")
        _check_non_negative(self.insurance_deductibles, "insurance_deductibles")
        return self


class AccountBalance(BaseModel):
    """A single account's reported balance with categorization metadata.

    ``category="trust"`` is accepted so methods can filter it out safely;
    however, trust accounts should be summed into ``FullReportData.trust_value``
    *before* passing to the engine — including them in the ``accounts`` list
    will cause them to be silently skipped with a DEBUG log.
    """

    balance: Decimal = Field(default=_ZERO)
    category: Literal["retirement", "non_retirement", "trust"]
    belongs_to_client: Literal["client1", "client2", "joint"]

    @field_validator("balance", mode="before")
    @classmethod
    def _coerce(cls, v: object) -> Decimal:
        return coerce_decimal(v, "AccountBalance.balance")

    @model_validator(mode="after")
    def _validate(self) -> AccountBalance:
        _check_non_negative(self.balance, "AccountBalance.balance")
        return self


class LiabilityBalance(BaseModel):
    """A single liability's current outstanding balance."""

    balance: Decimal = Field(default=_ZERO)
    label: str = Field(default="", description="Human-readable identifier for logging")

    @field_validator("balance", mode="before")
    @classmethod
    def _coerce(cls, v: object) -> Decimal:
        return coerce_decimal(v, "LiabilityBalance.balance")

    @model_validator(mode="after")
    def _validate(self) -> LiabilityBalance:
        _check_non_negative(self.balance, "LiabilityBalance.balance")
        return self


class FullReportData(BaseModel):
    """Aggregated input for ``CalculationEngine.calculate_all()``.

    The caller (``report_service._snapshot_to_engine_input()``) is responsible
    for hydrating this from ``snapshot_data`` JSON.

    Trust accounts are kept separate (``trust_value``) because they represent
    real-estate / Zillow market values rather than investment-account balances.
    """

    sacs: SacsInput
    private_reserve_inputs: PrivateReserveInputs
    accounts: list[AccountBalance] = Field(
        default_factory=list,
        description="Retirement and non-retirement accounts (trust excluded)",
    )
    trust_value: Decimal = Field(
        default=_ZERO,
        description="Pre-summed total of all trust / real-estate assets",
    )
    liabilities: list[LiabilityBalance] = Field(default_factory=list)

    @field_validator("trust_value", mode="before")
    @classmethod
    def _coerce_trust(cls, v: object) -> Decimal:
        return coerce_decimal(v, "trust_value")

    @model_validator(mode="after")
    def _validate_trust(self) -> FullReportData:
        _check_non_negative(self.trust_value, "trust_value")
        return self


class CalculatedReport(BaseModel):
    """Complete output of ``CalculationEngine.calculate_all()``.

    Every Decimal field is quantized to exactly 2 decimal places.
    ``validation_timestamp`` records when the calculation was performed (UTC).
    """

    # SACS
    excess: Decimal
    is_negative_cash_flow: bool

    # Reserves
    private_reserve_target: Decimal

    # TCC — investment assets
    client1_retirement_total: Decimal
    client2_retirement_total: Decimal
    non_retirement_total: Decimal
    trust_total: Decimal
    grand_total_net_worth: Decimal

    # TCC — liabilities (never subtracted from net worth per client policy)
    liabilities_total: Decimal
    net_worth_minus_liabilities: Decimal

    # Audit metadata
    validation_timestamp: datetime


# ---------------------------------------------------------------------------
# CalculationEngine
# ---------------------------------------------------------------------------

class CalculationEngine:
    """Pure arithmetic engine for quarterly financial report calculations.

    All methods are **static** — this class holds no instance state.
    The primary entry point is ``CalculationEngine.calculate_all(data)``.

    Caching note
    ------------
    Results are not memoized.  Pydantic models are mutable and therefore not
    hashable by default.  If repeated calls with identical inputs are a
    concern, cache at the call-site using ``data.model_dump_json()`` as the
    key.

    Thread safety
    -------------
    Fully thread-safe — no shared mutable state.
    """

    # ------------------------------------------------------------------
    # 1. SACS — cash-flow excess
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_sacs(data: SacsInput) -> SacsOutput:
        """Compute monthly cash-flow excess from inflow and outflow.

        Formula::

            excess = inflow - outflow

        A negative result (outflow > inflow) is **not** an error; the client
        may intentionally draw from reserves.  A warning is logged and the
        ``is_negative_cash_flow`` flag is set on the output.

        Args:
            data: ``SacsInput`` with both fields as non-negative ``Decimal``.

        Returns:
            ``SacsOutput`` with ``excess`` quantized to 2 d.p.

        Raises:
            InvalidInputError: If either field is negative.

        Examples:
            >>> result = CalculationEngine.calculate_sacs(
            ...     SacsInput(inflow=Decimal("8500"), outflow=Decimal("4000"))
            ... )
            >>> result.excess
            Decimal('4500.00')
            >>> result.is_negative_cash_flow
            False

            >>> result = CalculationEngine.calculate_sacs(
            ...     SacsInput(inflow=Decimal("3000"), outflow=Decimal("4500"))
            ... )
            >>> result.excess
            Decimal('-1500.00')
            >>> result.is_negative_cash_flow
            True
        """
        excess = quantize_currency(data.inflow - data.outflow)
        negative = excess < _ZERO

        if negative:
            logger.warning(
                "calculate_sacs: negative cash flow — inflow=%.2f outflow=%.2f excess=%.2f; "
                "client is spending more than their inflow",
                data.inflow, data.outflow, excess,
            )
        else:
            logger.debug(
                "calculate_sacs: inflow=%.2f outflow=%.2f → excess=%.2f",
                data.inflow, data.outflow, excess,
            )

        return SacsOutput(excess=excess, is_negative_cash_flow=negative)

    # ------------------------------------------------------------------
    # 2. Private reserve target
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_private_reserve_target(inputs: PrivateReserveInputs) -> Decimal:
        """Compute the recommended private reserve target balance.

        Formula::

            target = (6 × monthly_expenses) + insurance_deductibles

        The 6-month multiplier provides a buffer equal to half a year of
        living expenses.  Insurance deductibles are added on top so the
        client can absorb a worst-case deductible payment without liquidating
        investments.

        Args:
            inputs: ``PrivateReserveInputs`` with both fields as non-negative
                ``Decimal``.

        Returns:
            ``Decimal`` quantized to 2 d.p.

        Raises:
            InvalidInputError: If either field is negative.

        Examples:
            >>> CalculationEngine.calculate_private_reserve_target(
            ...     PrivateReserveInputs(
            ...         monthly_expenses=Decimal("7000"),
            ...         insurance_deductibles=Decimal("3500"),
            ...     )
            ... )
            Decimal('45500.00')

            >>> CalculationEngine.calculate_private_reserve_target(
            ...     PrivateReserveInputs(monthly_expenses=Decimal("5000"))
            ... )
            Decimal('30000.00')
        """
        target = quantize_currency(
            _SIX * inputs.monthly_expenses + inputs.insurance_deductibles
        )
        logger.debug(
            "calculate_private_reserve_target: 6 × %.2f + %.2f = %.2f",
            inputs.monthly_expenses, inputs.insurance_deductibles, target,
        )
        return target

    # ------------------------------------------------------------------
    # 3. Retirement totals by owner
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_retirement_totals(
        accounts: list[AccountBalance],
    ) -> tuple[Decimal, Decimal]:
        """Sum retirement account balances, separated by owning spouse.

        Only ``category="retirement"`` accounts are included.  Non-retirement
        and trust entries are silently skipped (logged at DEBUG).

        Joint retirement accounts are split 50/50 between client1 and client2
        with a WARNING because joint retirement accounts are uncommon under
        IRS rules.

        Args:
            accounts: List of ``AccountBalance``.  Mixed categories are
                accepted; non-retirement entries are filtered out.

        Returns:
            ``(client1_total, client2_total)`` — both quantized to 2 d.p.

        Examples:
            >>> accs = [
            ...     AccountBalance(balance=Decimal("120000"), category="retirement",     belongs_to_client="client1"),
            ...     AccountBalance(balance=Decimal("80000"),  category="retirement",     belongs_to_client="client2"),
            ...     AccountBalance(balance=Decimal("55000"),  category="non_retirement", belongs_to_client="joint"),
            ... ]
            >>> CalculationEngine.calculate_retirement_totals(accs)
            (Decimal('120000.00'), Decimal('80000.00'))
        """
        client1 = Decimal(0)
        client2 = Decimal(0)
        skipped = 0

        for acc in accounts:
            if acc.category != "retirement":
                skipped += 1
                continue
            if acc.belongs_to_client == "client1":
                client1 += acc.balance
            elif acc.belongs_to_client == "client2":
                client2 += acc.balance
            else:  # "joint"
                half = acc.balance / 2
                client1 += half
                client2 += half
                logger.warning(
                    "calculate_retirement_totals: joint retirement balance=%.2f "
                    "split 50/50 — verify ownership with advisor",
                    acc.balance,
                )

        result = (quantize_currency(client1), quantize_currency(client2))
        logger.debug(
            "calculate_retirement_totals: client1=%.2f client2=%.2f "
            "(%d non-retirement entries skipped)",
            result[0], result[1], skipped,
        )
        return result

    # ------------------------------------------------------------------
    # 4. Non-retirement total
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_non_retirement_total(accounts: list[AccountBalance]) -> Decimal:
        """Sum non-retirement (brokerage / joint) account balances.

        Accounts with ``category="retirement"`` and ``category="trust"`` are
        excluded.  All ``belongs_to_client`` values are included — joint
        brokerage accounts are a normal investable asset.

        Args:
            accounts: List of ``AccountBalance``.  Only ``non_retirement``
                entries contribute to the total.

        Returns:
            ``Decimal`` quantized to 2 d.p.

        Raises:
            InvalidInputError: (propagated from ``AccountBalance`` validator)
                if any balance is negative.

        Examples:
            >>> accs = [
            ...     AccountBalance(balance=Decimal("55000"),  category="non_retirement", belongs_to_client="joint"),
            ...     AccountBalance(balance=Decimal("120000"), category="retirement",     belongs_to_client="client1"),
            ...     AccountBalance(balance=Decimal("450000"), category="trust",          belongs_to_client="joint"),
            ... ]
            >>> CalculationEngine.calculate_non_retirement_total(accs)
            Decimal('55000.00')
        """
        total = Decimal(0)
        skipped = 0
        for acc in accounts:
            if acc.category == "non_retirement":
                total += acc.balance
            else:
                skipped += 1

        result = quantize_currency(total)
        logger.debug(
            "calculate_non_retirement_total: %.2f (%d non-matching entries skipped)",
            result, skipped,
        )
        return result

    # ------------------------------------------------------------------
    # 5. Net worth (gross — liabilities excluded per client requirement)
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_net_worth(
        retirement_client1: Decimal,
        retirement_client2: Decimal,
        non_retirement: Decimal,
        trust_value: Decimal,
    ) -> Decimal:
        """Compute total gross investment net worth.

        Per the client's financial reporting requirements, **liabilities are
        never subtracted** from this figure.  They appear separately on the
        report as ``liabilities_total``.

        Formula::

            net_worth = retirement_client1 + retirement_client2
                       + non_retirement + trust_value

        Args:
            retirement_client1: Client 1's total retirement balance.
            retirement_client2: Client 2's total retirement balance.
            non_retirement:     Total non-retirement (brokerage / joint) balance.
            trust_value:        Real-estate / trust asset value (Zillow / market).

        Returns:
            ``Decimal`` quantized to 2 d.p.

        Raises:
            InvalidInputError: If any argument is negative.

        Examples:
            >>> CalculationEngine.calculate_net_worth(
            ...     Decimal("120000"), Decimal("80000"),
            ...     Decimal("55000"),  Decimal("450000"),
            ... )
            Decimal('705000.00')
        """
        for val, name in (
            (retirement_client1, "retirement_client1"),
            (retirement_client2, "retirement_client2"),
            (non_retirement, "non_retirement"),
            (trust_value, "trust_value"),
        ):
            _check_non_negative(val, name)

        total = quantize_currency(
            retirement_client1 + retirement_client2 + non_retirement + trust_value
        )
        logger.debug(
            "calculate_net_worth: ret1=%.2f ret2=%.2f non_ret=%.2f trust=%.2f → %.2f",
            retirement_client1, retirement_client2, non_retirement, trust_value, total,
        )
        return total

    # ------------------------------------------------------------------
    # 6. Liabilities total
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_liabilities_total(liabilities: list[LiabilityBalance]) -> Decimal:
        """Sum all outstanding liability balances.

        Liabilities are presented as a separate informational figure on the
        quarterly report.  They are **never** subtracted from net worth per
        the client's reporting conventions.

        Args:
            liabilities: List of ``LiabilityBalance`` with non-negative
                balances.

        Returns:
            ``Decimal`` quantized to 2 d.p.

        Examples:
            >>> CalculationEngine.calculate_liabilities_total([
            ...     LiabilityBalance(balance=Decimal("280000"), label="Mortgage"),
            ...     LiabilityBalance(balance=Decimal("15000"),  label="Auto Loan"),
            ... ])
            Decimal('295000.00')

            >>> CalculationEngine.calculate_liabilities_total([])
            Decimal('0.00')
        """
        total = quantize_currency(
            sum((lib.balance for lib in liabilities), start=Decimal(0))
        )
        logger.debug(
            "calculate_liabilities_total: %.2f (%d liabilities)",
            total, len(liabilities),
        )
        return total

    # ------------------------------------------------------------------
    # 7. Full orchestration
    # ------------------------------------------------------------------

    @classmethod
    def calculate_all(cls, data: FullReportData) -> CalculatedReport:
        """Run every calculation in order and return a complete ``CalculatedReport``.

        Orchestration sequence
        ----------------------
        1. SACS → ``excess``, ``is_negative_cash_flow``
        2. Private reserve target
        3. Retirement totals by owner (client1, client2)
        4. Non-retirement total
        5. Net worth (gross — retirement + non-retirement + trust)
        6. Liabilities total
        7. Net worth minus liabilities (informational)

        Args:
            data: ``FullReportData`` aggregating all account and SACS inputs.

        Returns:
            ``CalculatedReport`` with every field quantized to 2 d.p. and a
            UTC ``validation_timestamp``.

        Raises:
            InvalidInputError: Propagated from any sub-method if an input is
                out of domain.
            CalculationError:  For unexpected arithmetic failures.

        Examples:
            >>> from decimal import Decimal
            >>> data = FullReportData(
            ...     sacs=SacsInput(inflow=Decimal("15000"), outflow=Decimal("7000")),
            ...     private_reserve_inputs=PrivateReserveInputs(
            ...         monthly_expenses=Decimal("7000"),
            ...         insurance_deductibles=Decimal("3500"),
            ...     ),
            ...     accounts=[
            ...         AccountBalance(balance=Decimal("120000"), category="retirement",    belongs_to_client="client1"),
            ...         AccountBalance(balance=Decimal("55000"),  category="non_retirement", belongs_to_client="joint"),
            ...     ],
            ...     trust_value=Decimal("450000"),
            ...     liabilities=[LiabilityBalance(balance=Decimal("280000"), label="Mortgage")],
            ... )
            >>> r = CalculationEngine.calculate_all(data)
            >>> r.excess
            Decimal('8000.00')
            >>> r.private_reserve_target   # (6 × 7000) + 3500
            Decimal('45500.00')
            >>> r.grand_total_net_worth    # 120000 + 0 + 55000 + 450000
            Decimal('625000.00')
            >>> r.liabilities_total
            Decimal('280000.00')
            >>> r.net_worth_minus_liabilities
            Decimal('345000.00')
        """
        logger.debug("calculate_all: starting; accounts=%d liabilities=%d",
                     len(data.accounts), len(data.liabilities))

        sacs_out = cls.calculate_sacs(data.sacs)

        private_reserve = cls.calculate_private_reserve_target(data.private_reserve_inputs)

        client1_ret, client2_ret = cls.calculate_retirement_totals(data.accounts)

        non_ret = cls.calculate_non_retirement_total(data.accounts)

        net_worth = cls.calculate_net_worth(
            client1_ret, client2_ret, non_ret, data.trust_value
        )

        liab_total = cls.calculate_liabilities_total(data.liabilities)

        net_worth_minus_liab = quantize_currency(net_worth - liab_total)

        result = CalculatedReport(
            excess=sacs_out.excess,
            is_negative_cash_flow=sacs_out.is_negative_cash_flow,
            private_reserve_target=private_reserve,
            client1_retirement_total=client1_ret,
            client2_retirement_total=client2_ret,
            non_retirement_total=non_ret,
            trust_total=data.trust_value,
            grand_total_net_worth=net_worth,
            liabilities_total=liab_total,
            net_worth_minus_liabilities=net_worth_minus_liab,
            validation_timestamp=datetime.now(timezone.utc),
        )

        logger.info(
            "calculate_all: excess=%.2f net_worth=%.2f liabilities=%.2f "
            "net_worth_minus_liab=%.2f cash_flow_negative=%s",
            result.excess, result.grand_total_net_worth,
            result.liabilities_total, result.net_worth_minus_liabilities,
            result.is_negative_cash_flow,
        )
        return result
