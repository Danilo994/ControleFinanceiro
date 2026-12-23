"""importação de extratos

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LINKED_TABLES = ("transactions", "investment_movements", "investment_snapshots")


def _supports_alter_fk() -> bool:
    return op.get_context().dialect.name != "sqlite"


def upgrade() -> None:
    op.create_table(
        "statement_imports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bank", sa.String(length=20), nullable=False),
        sa.Column("account", sa.String(length=40), nullable=False),
        sa.Column("holder", sa.String(length=120), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("opening_balance", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("closing_balance", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_statement_imports")),
        sa.UniqueConstraint("file_sha256", name=op.f("uq_statement_imports_file_sha256")),
    )

    op.add_column("investments", sa.Column("account_key", sa.String(length=60), nullable=True))
    op.create_index(
        "ux_investments_account_key", "investments", ["account_key"], unique=True,
        mssql_where=sa.text("account_key IS NOT NULL"), sqlite_where=sa.text("account_key IS NOT NULL"),
    )

    for table in LINKED_TABLES:
        op.add_column(table, sa.Column("import_id", sa.Integer(), nullable=True))
        if _supports_alter_fk():
            op.create_foreign_key(
                op.f(f"fk_{table}_import_id_statement_imports"), table, "statement_imports",
                ["import_id"], ["id"], ondelete="SET NULL",
            )


def downgrade() -> None:
    for table in LINKED_TABLES:
        if _supports_alter_fk():
            op.drop_constraint(op.f(f"fk_{table}_import_id_statement_imports"), table, type_="foreignkey")
        op.drop_column(table, "import_id")
    op.drop_index("ux_investments_account_key", table_name="investments")
    op.drop_column("investments", "account_key")
    op.drop_table("statement_imports")
