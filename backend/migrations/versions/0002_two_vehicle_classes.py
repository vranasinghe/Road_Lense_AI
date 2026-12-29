"""three-wheelers and vans"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OLD = ("bicycle", "car", "motorcycle", "bus", "truck")
NEW = (*OLD, "three_wheeler", "van")


def _checks(classes: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_crossing_events_vehicle_class"), "crossing_events")
    op.create_check_constraint(
        op.f("ck_crossing_events_vehicle_class"),
        "crossing_events",
        f"vehicle_class IN ({', '.join(repr(c) for c in classes)})",
    )
    op.create_check_constraint(
        op.f("ck_traffic_aggregates_classes"),
        "traffic_aggregates",
        f"crossings = {' + '.join(classes)}",
    )


def upgrade() -> None:
    op.drop_constraint(op.f("ck_traffic_aggregates_classes"), "traffic_aggregates")
    for name in ("three_wheeler", "van"):
        # Earlier sessions used a model without these classes, so 0 is what it counted.
        op.add_column(
            "traffic_aggregates",
            sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text("0")),
        )
        op.alter_column("traffic_aggregates", name, server_default=None)
    _checks(NEW)


def downgrade() -> None:
    """Stops, and changes nothing, if three-wheelers or vans were counted."""
    op.drop_constraint(op.f("ck_traffic_aggregates_classes"), "traffic_aggregates")
    _checks(OLD)
    for name in ("three_wheeler", "van"):
        op.drop_column("traffic_aggregates", name)
