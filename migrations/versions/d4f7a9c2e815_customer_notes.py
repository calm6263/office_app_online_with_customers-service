"""customer relations: leads, internal notes, follow-ups, tags

Revision ID: d4f7a9c2e815
Revises: 37673564407d
"""
from alembic import op
import sqlalchemy as sa

revision = "d4f7a9c2e815"
down_revision = "37673564407d"
branch_labels = None
depends_on = None

TABLES = ["lead", "customer_note", "follow_up", "customer_tag"]


def target_columns():
    return [sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.id", ondelete="CASCADE")),
            sa.Column("lead_id", sa.Integer(), sa.ForeignKey("lead.id", ondelete="CASCADE"))]


def upgrade():
    op.create_table(
        "lead",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("email", sa.String(100), nullable=False),
        sa.Column("service", sa.String(120), nullable=False),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.id", ondelete="SET NULL")),
        sa.Column("consent_version", sa.String(20), nullable=False),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "customer_note",
        sa.Column("id", sa.Integer(), primary_key=True),
        *target_columns(),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("author", sa.String(50), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("(customer_id IS NULL) <> (lead_id IS NULL)", name="ck_customer_note_target"),
    )
    op.create_table(
        "follow_up",
        sa.Column("id", sa.Integer(), primary_key=True),
        *target_columns(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="SET NULL")),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("done_at", sa.DateTime()),
        sa.Column("done_by", sa.String(50), nullable=False),
        sa.CheckConstraint("(customer_id IS NULL) <> (lead_id IS NULL)", name="ck_follow_up_target"),
    )
    op.create_table(
        "customer_tag",
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("name", sa.String(30), primary_key=True),
    )
    for table, column in (("lead", "phone"), ("lead", "status"), ("lead", "customer_id"), ("customer_note", "customer_id"),
                          ("customer_note", "lead_id"), ("follow_up", "customer_id"), ("follow_up", "lead_id"),
                          ("follow_up", "assignee_id"), ("customer_tag", "name")):
        op.create_index(f"ix_{table}_{column}", table, [column])
    op.create_index("ix_follow_up_open", "follow_up", ["done_at", "due_on"])
    if op.get_bind().dialect.name == "postgresql":
        # internal records: staff only, the customer never sees them
        for table in TABLES:
            op.execute(f"""ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
                ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
                CREATE POLICY staff_only ON {table} USING (app_is_staff()) WITH CHECK (app_is_staff());""")


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table)
