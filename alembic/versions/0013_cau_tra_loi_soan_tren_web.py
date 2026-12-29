"""cau tra loi mau soan tren web, cho duyet"""

import sqlalchemy as sa

from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'answers',
        sa.Column('doc_id', sa.Text(), server_default='', nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('base', sa.Text(), server_default='', nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_answers_author_id')),
        sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], name=op.f('fk_answers_reviewer_id')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_answers')),
    )


def downgrade() -> None:
    op.drop_table('answers')
