"""Initial schema — clients, accounts, liabilities, quarterly_reports

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-06-01 00:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("dob", sa.Date(), nullable=False),
        sa.Column("ssn_last4", sa.String(4), nullable=False),
        sa.Column("is_married", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("spouse_first_name", sa.String(100), nullable=True),
        sa.Column("spouse_last_name", sa.String(100), nullable=True),
        sa.Column("spouse_dob", sa.Date(), nullable=True),
        sa.Column("monthly_salary", sa.Numeric(10, 2), nullable=False),
        sa.Column("monthly_expense_budget", sa.Numeric(10, 2), nullable=False),
        sa.Column("private_reserve_target", sa.Numeric(10, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
    )
    op.create_index(op.f("ix_clients_dob"), "clients", ["dob"], unique=False)

    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column(
            "account_category",
            sa.Enum("retirement", "non_retirement", "trust", name="accountcategory"),
            nullable=False,
        ),
        sa.Column(
            "account_type",
            sa.Enum(
                "IRA", "Roth IRA", "401K", "pension", "brokerage", "joint", "trust",
                name="accounttype",
            ),
            nullable=False,
        ),
        sa.Column("account_name", sa.String(200), nullable=False),
        sa.Column("balance", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("last_four", sa.String(4), nullable=True),
        sa.Column("cash_balance", sa.Numeric(15, 2), nullable=True),
        sa.Column(
            "belongs_to_client",
            sa.Enum("client1", "client2", "joint", name="belongsto"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"],
            name=op.f("fk_accounts_client_id_clients"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
    )
    op.create_index(op.f("ix_accounts_client_id"), "accounts", ["client_id"], unique=False)

    op.create_table(
        "liabilities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column(
            "liability_type",
            sa.Enum(
                "mortgage", "auto_loan", "personal_loan", "credit_card", "other",
                name="liabilitytype",
            ),
            nullable=False,
        ),
        sa.Column("balance", sa.Numeric(15, 2), nullable=False),
        sa.Column("interest_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("institution", sa.String(200), nullable=True),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"],
            name=op.f("fk_liabilities_client_id_clients"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liabilities")),
    )
    op.create_index(op.f("ix_liabilities_client_id"), "liabilities", ["client_id"], unique=False)

    op.create_table(
        "quarterly_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("report_quarter", sa.Integer(), nullable=False),
        sa.Column("report_year", sa.Integer(), nullable=False),
        sa.Column("snapshot_data", sa.JSON(), nullable=True),
        sa.Column("sacs_pdf_path", sa.String(500), nullable=True),
        sa.Column("tcc_pdf_path", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"],
            name=op.f("fk_quarterly_reports_client_id_clients"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quarterly_reports")),
        sa.UniqueConstraint(
            "client_id", "report_year", "report_quarter",
            name="uq_quarterly_reports_client_year_quarter",
        ),
    )
    op.create_index(
        op.f("ix_quarterly_reports_client_id"), "quarterly_reports", ["client_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_quarterly_reports_client_id"), table_name="quarterly_reports")
    op.drop_table("quarterly_reports")

    op.drop_index(op.f("ix_liabilities_client_id"), table_name="liabilities")
    op.drop_table("liabilities")

    op.drop_index(op.f("ix_accounts_client_id"), table_name="accounts")
    op.drop_table("accounts")

    op.drop_index(op.f("ix_clients_dob"), table_name="clients")
    op.drop_table("clients")
