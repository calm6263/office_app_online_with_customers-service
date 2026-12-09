"""row level security for customer order data

Revision ID: a1c3e5f7b902
Revises: f2df2a51bdb0
"""
from alembic import op

revision = "a1c3e5f7b902"
down_revision = "f2df2a51bdb0"
branch_labels = None
depends_on = None

# tables keyed by request_id: visible to staff/system or to the owner of the order
CHILD_TABLES = [
    "request_languages", "request_workflow", "request_details", "request_location", "request_file",
    "request_options", "request_payment", "request_work_stage", "request_assignment", "order_event",
    "quote_version", "customer_message", "order_submission",
]
ALL_TABLES = ["service_request", "transaction", "transaction_file", "online_checkout", "consent_record"] + CHILD_TABLES


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
    CREATE OR REPLACE FUNCTION app_role() RETURNS text LANGUAGE sql STABLE AS
      $$ SELECT coalesce(nullif(current_setting('app.role', true), ''), 'anon') $$;
    CREATE OR REPLACE FUNCTION app_customer() RETURNS integer LANGUAGE sql STABLE AS
      $$ SELECT nullif(current_setting('app.customer_id', true), '')::integer $$;
    CREATE OR REPLACE FUNCTION app_is_staff() RETURNS boolean LANGUAGE sql STABLE AS
      $$ SELECT app_role() IN ('staff', 'system') $$;
    CREATE OR REPLACE FUNCTION can_see_request(rid integer) RETURNS boolean LANGUAGE sql STABLE AS
      $$ SELECT app_is_staff() OR EXISTS (
           SELECT 1 FROM service_request r WHERE r.id = rid AND r.customer_id = app_customer()) $$;
    CREATE OR REPLACE FUNCTION can_see_transaction(tid integer) RETURNS boolean LANGUAGE sql STABLE AS
      $$ SELECT app_is_staff() OR EXISTS (
           SELECT 1 FROM service_request r WHERE r.transaction_id = tid AND r.customer_id = app_customer()) $$;
    """)
    for table in ALL_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY; ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;')
    op.execute("""CREATE POLICY owner_or_staff ON service_request
        USING (app_is_staff() OR customer_id = app_customer())
        WITH CHECK (app_is_staff() OR customer_id = app_customer())""")
    for table in CHILD_TABLES:
        op.execute(f'''CREATE POLICY owner_or_staff ON "{table}"
            USING (can_see_request(request_id)) WITH CHECK (can_see_request(request_id))''')
    op.execute("""CREATE POLICY owner_or_staff ON "transaction"
        USING (can_see_transaction(id)) WITH CHECK (app_is_staff())""")
    for table in ("transaction_file", "online_checkout"):
        op.execute(f'''CREATE POLICY owner_or_staff ON "{table}"
            USING (can_see_transaction(transaction_id)) WITH CHECK (can_see_transaction(transaction_id))''')
    op.execute("""CREATE POLICY owner_or_staff ON consent_record
        USING (app_is_staff() OR customer_id = app_customer())
        WITH CHECK (app_is_staff() OR customer_id = app_customer())""")


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in ALL_TABLES:
        op.execute(f'DROP POLICY IF EXISTS owner_or_staff ON "{table}"; ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY; ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY;')
    op.execute("""DROP FUNCTION IF EXISTS can_see_transaction(integer); DROP FUNCTION IF EXISTS can_see_request(integer);
        DROP FUNCTION IF EXISTS app_is_staff(); DROP FUNCTION IF EXISTS app_customer(); DROP FUNCTION IF EXISTS app_role();""")
