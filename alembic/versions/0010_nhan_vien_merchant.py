"""nhan vien Merchant: ten, Zalo rieng, nguoi phu trach tung Page"""

import sqlalchemy as sa

from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('name', sa.Text(), server_default='', nullable=False))
    op.add_column('users', sa.Column('zalo_chat_id', sa.Text(), server_default='', nullable=False))
    op.add_column('pages', sa.Column('merchant_id', sa.Integer(), nullable=True))
    op.create_foreign_key(op.f('fk_pages_merchant_id'), 'pages', 'users', ['merchant_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint(op.f('fk_pages_merchant_id'), 'pages', type_='foreignkey')
    op.drop_column('pages', 'merchant_id')
    op.drop_column('users', 'zalo_chat_id')
    op.drop_column('users', 'name')
