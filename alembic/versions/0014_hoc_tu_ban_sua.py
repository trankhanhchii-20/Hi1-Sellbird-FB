"""cau hoc tu ban soan CSKH da sua. Chi them cot, vi ma cu con chay trong luc cap nhat."""

import sqlalchemy as sa

from alembic import op

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('answers', sa.Column('origin', sa.Text(), server_default='', nullable=False))
    op.add_column('answers', sa.Column('draft_text', sa.Text(), server_default='', nullable=False))
    op.add_column('answers', sa.Column('reason', sa.Text(), server_default='', nullable=False))
    op.add_column('answers', sa.Column('seen', sa.Integer(), server_default='1', nullable=False))
    op.add_column('answers', sa.Column('conversation_id', sa.Integer(), nullable=True))
    op.create_foreign_key(op.f('fk_answers_conversation_id'), 'answers', 'conversations', ['conversation_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint(op.f('fk_answers_conversation_id'), 'answers', type_='foreignkey')
    for name in ('conversation_id', 'seen', 'reason', 'draft_text', 'origin'):
        op.drop_column('answers', name)
