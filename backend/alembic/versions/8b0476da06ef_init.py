"""init

Revision ID: 8b0476da06ef
Revises: 6c7102c52248
Create Date: 2026-02-03 16:17:28.920580

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8b0476da06ef'
down_revision: Union[str, Sequence[str], None] = '6c7102c52248'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
