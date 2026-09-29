"""seed balance adjustment category

Revision ID: 79622999d3c4
Revises: 8b1c4f9a2e3d
Create Date: 2026-09-29 00:00:00.000000

Adds the permanent, non-deletable "Balance Adjustment" category row (see
specs.md § `categories`), tagged onto every one-off adjustment transaction
written by the "Balance adjustments" flow so they're excluded from budget
reporting. Also adds `categories.system_role`, which identifies the
"Uncategorized" and "Balance Adjustment" rows by something other than their
(editable) `name`, so a rename can't break the fallback-category /
balance-adjustment lookups that depend on finding them.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '79622999d3c4'
down_revision = '8b1c4f9a2e3d'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('categories') as batch_op:
        batch_op.add_column(
            sa.Column(
                'system_role',
                sa.Enum('uncategorized', 'balance_adjustment', name='categorysystemrole'),
                nullable=True,
            )
        )

    categories = sa.table(
        'categories',
        sa.column('name', sa.String),
        sa.column('system_role', sa.String),
    )
    op.execute(
        categories.update()
        .where(categories.c.name == 'Uncategorized')
        .values(system_role='uncategorized')
    )

    op.bulk_insert(
        sa.table(
            'categories',
            sa.column('name', sa.String),
            sa.column('icon', sa.String),
            sa.column('is_system', sa.Boolean),
            sa.column('system_role', sa.String),
        ),
        [
            {
                'name': 'Balance Adjustment',
                'icon': 'bi-arrow-repeat',
                'is_system': True,
                'system_role': 'balance_adjustment',
            }
        ],
    )


def downgrade():
    categories = sa.table('categories', sa.column('name', sa.String))
    op.execute(categories.delete().where(categories.c.name == 'Balance Adjustment'))
    with op.batch_alter_table('categories') as batch_op:
        batch_op.drop_column('system_role')
