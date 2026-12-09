"""money columns cannot be negative

Revision ID: c5e8a1d3f246
Revises: b03fd540b323
"""
from alembic import op

revision = "c5e8a1d3f246"
down_revision = "b03fd540b323"
branch_labels = None
depends_on = None

CHECKS = [("ck_transaction_total", "total >= 0"), ("ck_transaction_paid", "paid_amount >= 0"),
          ("ck_transaction_remaining", "remaining_amount >= 0")]


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SELECT set_config('app.role', 'system', true)")
        # repair rows created before the rule (e.g. overpaid installments) so the constraint can be added
        op.execute('UPDATE "transaction" SET remaining_amount = 0 WHERE remaining_amount < 0')
        op.execute('UPDATE "transaction" SET paid_amount = 0 WHERE paid_amount < 0')
    with op.batch_alter_table("transaction") as batch:
        for name, condition in CHECKS:
            batch.create_check_constraint(name, condition)


def downgrade():
    with op.batch_alter_table("transaction") as batch:
        for name, _ in CHECKS:
            batch.drop_constraint(name, type_="check")
