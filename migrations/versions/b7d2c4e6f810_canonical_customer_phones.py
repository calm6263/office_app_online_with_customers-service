"""store customer phones in one canonical form (+7 (XXX) XXX-XX-XX for Russian numbers)

Revision ID: b7d2c4e6f810
Revises: ae4625954e79
"""
import re

import sqlalchemy as sa
from alembic import op

revision = "b7d2c4e6f810"
down_revision = "ae4625954e79"
branch_labels = None
depends_on = None


def canonical(value):
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}"


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("SELECT set_config('app.role', 'system', true)")
    rows = bind.execute(sa.text("SELECT id, phone FROM customer WHERE phone NOT LIKE 'guest:%'")).all()
    taken = {phone for _, phone in rows}
    for customer_id, phone in rows:
        new = canonical(phone)
        # never merge two accounts: leave a number unchanged when its canonical form already exists
        if new and new != phone and new not in taken:
            bind.execute(sa.text("UPDATE customer SET phone = :p WHERE id = :i"), {"p": new, "i": customer_id})
            taken.discard(phone)
            taken.add(new)


def downgrade():
    pass  # canonical numbers are valid input; nothing to restore
