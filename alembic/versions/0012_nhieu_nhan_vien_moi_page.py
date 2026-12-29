"""mot Page co nhieu nhan vien Merchant phu trach

Giu cot merchant_id: cap-nhat chay migration khi ma cu con dang chay. Xoa cot o mot ban sau."""

import sqlalchemy as sa

from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('merchant_ids', sa.JSON(), server_default='[]', nullable=False))
    op.add_column('pages', sa.Column('notify_team', sa.Boolean(), server_default='false', nullable=False))
    op.execute("UPDATE pages SET merchant_ids = json_build_array(merchant_id) WHERE merchant_id IS NOT NULL")


def downgrade() -> None:
    op.drop_column('pages', 'notify_team')
    op.drop_column('pages', 'merchant_ids')
