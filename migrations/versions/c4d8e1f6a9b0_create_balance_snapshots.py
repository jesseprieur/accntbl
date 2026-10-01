"""create balance_snapshots

Revision ID: c4d8e1f6a9b0
Revises: 79622999d3c4
Create Date: 2026-09-30 00:00:00.000000

Adds `balance_snapshots`, written automatically whenever a balance
adjustment is made so the Statistics page can show a history of what the
12-month forward projection looked like right before each correction — see
specs.md § `balance_snapshots` and "Balance adjustments". Only the "before"
state is stored.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4d8e1f6a9b0'
down_revision = '79622999d3c4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'balance_snapshots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('account_type', sa.Enum('checking', 'credit_card', name='accounttype'), nullable=False),
        sa.Column('credit_card_id', sa.Integer(), nullable=True),
        sa.Column('window_start_date', sa.Date(), nullable=False),
        sa.Column('window_end_date', sa.Date(), nullable=False),
        sa.Column('min_amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('min_date', sa.Date(), nullable=False),
        sa.Column('max_amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('max_date', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['credit_card_id'], ['credit_cards.id']),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('balance_snapshots')
    sa.Enum(name='accounttype').drop(op.get_bind(), checkfirst=True)
