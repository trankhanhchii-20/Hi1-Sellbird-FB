"""mot Page co nhieu nhan vien Merchant phu trach"""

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
    op.drop_constraint(op.f('fk_pages_merchant_id'), 'pages', type_='foreignkey')
    op.drop_column('pages', 'merchant_id')


def downgrade() -> None:
    op.add_column('pages', sa.Column('merchant_id', sa.Integer(), nullable=True))
    op.create_foreign_key(op.f('fk_pages_merchant_id'), 'pages', 'users', ['merchant_id'], ['id'])
    op.execute("UPDATE pages SET merchant_id = (merchant_ids->>0)::int WHERE json_array_length(merchant_ids) > 0")
    op.drop_column('pages', 'notify_team')
    op.drop_column('pages', 'merchant_ids')
