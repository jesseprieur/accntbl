import enum
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import event

from app.extensions import db


class Kind(enum.Enum):
    cash = "cash"
    credit = "credit"


class CadenceType(enum.Enum):
    weekly = "weekly"
    biweekly = "biweekly"
    monthly = "monthly"
    semi_monthly = "semi_monthly"
    quarterly = "quarterly"
    yearly = "yearly"
    custom = "custom"


class CustomIntervalUnit(enum.Enum):
    days = "days"
    weeks = "weeks"
    months = "months"


class OccurrenceStatus(enum.Enum):
    attached = "attached"
    detached = "detached"
    skipped = "skipped"


class NeedsWantsSavings(enum.Enum):
    need = "need"
    want = "want"
    savings = "savings"


class AccountType(enum.Enum):
    checking = "checking"
    credit_card = "credit_card"


class CategorySystemRole(enum.Enum):
    """Identifies which permanent seeded category a row is, independent of
    its (editable) display name — see specs.md § `categories`.
    """

    uncategorized = "uncategorized"
    balance_adjustment = "balance_adjustment"


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


class CheckingAccount(db.Model):
    __tablename__ = "checking_accounts"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    starting_balance = db.Column(db.Numeric(12, 2), nullable=False)
    as_of_date = db.Column(db.Date, nullable=False)


class CreditCard(db.Model):
    __tablename__ = "credit_cards"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    statement_close_day = db.Column(db.Integer, nullable=False)
    payment_due_offset_days = db.Column(db.Integer, nullable=False)
    starting_balance = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    # Due date the (immutable, set-at-creation) starting_balance is seeded
    # onto — see specs.md § `credit_cards` and services/credit_card.py's
    # `compute_starting_balance_due_date`.
    starting_balance_due_date = db.Column(db.Date, nullable=True)

    @classmethod
    def set_default(cls, card):
        """Mark `card` as the one default card, unsetting every other row.

        App-level enforcement (see specs.md § `credit_cards`): SQLite's
        partial-unique-index-on-boolean support is awkward via Alembic batch
        mode, so "exactly one default" is enforced here instead of a DB
        constraint.
        """
        cls.query.filter(cls.id != card.id).update({"is_default": False})
        card.is_default = True

    def deletion_blocker(self):
        """Return a reason this card can't be deleted, or None if it can.

        See specs.md § `credit_cards` for the three block conditions. The
        "only one card" check is ordered first since a lone card is always
        the default, and the default-specific message ("promote another
        card first") would be misleading/impossible in that case.
        """
        if CreditCard.query.count() <= 1:
            return "Cannot delete the last remaining credit card."
        if Transaction.query.filter_by(credit_card_id=self.id).count() > 0 or (
            RecurringSeries.query.filter_by(credit_card_id=self.id).count() > 0
        ):
            return (
                "Cannot delete a credit card that is still referenced by "
                "transactions or recurring series. Reassign them first."
            )
        if self.is_default:
            return "Cannot delete the default credit card. Promote another card to default first."
        return None


CATEGORY_ICON_CHOICES = [
    "bi-cart",
    "bi-cart-plus",
    "bi-basket",
    "bi-shop",
    "bi-house-door",
    "bi-key",
    "bi-tools",
    "bi-lightning-charge",
    "bi-droplet",
    "bi-wifi",
    "bi-phone",
    "bi-car-front",
    "bi-fuel-pump",
    "bi-bus-front",
    "bi-airplane",
    "bi-suitcase",
    "bi-heart-pulse",
    "bi-capsule",
    "bi-hospital",
    "bi-cup-hot",
    "bi-cup-straw",
    "bi-scooter",
    "bi-film",
    "bi-controller",
    "bi-music-note-beamed",
    "bi-ticket-perforated",
    "bi-mortarboard",
    "bi-book",
    "bi-briefcase",
    "bi-piggy-bank",
    "bi-bank",
    "bi-fork-knife",
    "bi-prescription",
    "bi-gift",
    "bi-balloon",
    "bi-person-hearts",
    "bi-people",
    "bi-emoji-smile",
    "bi-feather",
    "bi-bug",
    "bi-gitlab",
    "bi-tree",
    "bi-umbrella",
]


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    icon = db.Column(db.String(64), nullable=True)
    # True only for the seeded "Uncategorized" and "Balance Adjustment" rows
    # (see the after_create event below and specs.md § `categories`) —
    # permanent rows, never a regular user-managed category.
    is_system = db.Column(db.Boolean, nullable=False, default=False)
    # Which permanent seeded row this is, or None for a regular user
    # category — looked up instead of matching on `name` so renaming a
    # system row's display name (name is otherwise a freely editable field)
    # can't break the fallback-category / balance-adjustment-tagging logic
    # that depends on finding it.
    system_role = db.Column(db.Enum(CategorySystemRole), nullable=True, default=None)

    @classmethod
    def get_uncategorized(cls):
        return cls.query.filter_by(system_role=CategorySystemRole.uncategorized).first()

    @classmethod
    def get_balance_adjustment(cls):
        return cls.query.filter_by(
            system_role=CategorySystemRole.balance_adjustment
        ).first()

    def deletion_blocker(self):
        """Return a reason this category can't be deleted, or None if it can.

        Mirrors CreditCard.deletion_blocker (see specs.md § `categories`):
        any category still referenced by a transaction/series must be
        reassigned first, and the permanent system rows can never be
        deleted at all.
        """
        if self.is_system:
            return f"The {self.name} category cannot be deleted."
        if Transaction.query.filter_by(category_id=self.id).count() > 0 or (
            RecurringSeries.query.filter_by(category_id=self.id).count() > 0
        ):
            return (
                "Cannot delete a category that is still referenced by "
                "transactions or recurring series. Reassign them first."
            )
        return None


@event.listens_for(Category.__table__, "after_create")
def _seed_system_categories(target, connection, **kwargs):
    """Seed the permanent system category rows whenever the `categories`
    table is created via `db.create_all()` (tests, ad hoc scripts).

    Real deployments create this table via Alembic migrations instead,
    which don't fire SQLAlchemy DDL events — that path seeds the same rows
    with explicit `INSERT`s in the migrations themselves.
    """
    connection.execute(
        target.insert(),
        [
            {
                "name": "Uncategorized",
                "icon": "bi-tag",
                "is_system": True,
                "system_role": CategorySystemRole.uncategorized.value,
            },
            {
                "name": "Balance Adjustment",
                "icon": "bi-arrow-repeat",
                "is_system": True,
                "system_role": CategorySystemRole.balance_adjustment.value,
            },
        ],
    )


class CreditDueOverride(db.Model):
    __tablename__ = "credit_due_overrides"
    __table_args__ = (
        db.UniqueConstraint("credit_card_id", "due_date", name="uq_credit_due_override_card_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    credit_card_id = db.Column(
        db.Integer, db.ForeignKey("credit_cards.id"), nullable=False
    )
    due_date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    notes = db.Column(db.Text, nullable=True)

    credit_card = db.relationship("CreditCard")


class BudgetClassificationMixin:
    """Shared `needs_wants_savings` + `category_id` columns, applied to both
    `Transaction` and `RecurringSeries` (see specs.md § "Budget
    classification"). A code-sharing device only — each row's
    classification is still independent between the two models.
    """

    needs_wants_savings = db.Column(
        db.Enum(NeedsWantsSavings), nullable=False, default=NeedsWantsSavings.need
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id"),
        nullable=False,
        default=lambda: Category.get_uncategorized().id,
    )


class RecurringSeries(BudgetClassificationMixin, db.Model):
    __tablename__ = "recurring_series"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.Enum(Kind), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    cadence_type = db.Column(db.Enum(CadenceType), nullable=False)
    custom_interval_value = db.Column(db.Integer, nullable=True)
    custom_interval_unit = db.Column(db.Enum(CustomIntervalUnit), nullable=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    credit_card_id = db.Column(
        db.Integer, db.ForeignKey("credit_cards.id"), nullable=True
    )
    amount_logic = db.Column(db.JSON, nullable=True)

    transactions = db.relationship("Transaction", back_populates="recurring_series")
    credit_card = db.relationship("CreditCard")
    category = db.relationship("Category")


class Transaction(BudgetClassificationMixin, db.Model):
    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.Enum(Kind), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text, nullable=True)
    recurring_series_id = db.Column(
        db.Integer, db.ForeignKey("recurring_series.id"), nullable=True
    )
    occurrence_status = db.Column(
        db.Enum(OccurrenceStatus), nullable=True, default=None
    )
    credit_card_id = db.Column(
        db.Integer, db.ForeignKey("credit_cards.id"), nullable=True
    )

    recurring_series = db.relationship("RecurringSeries", back_populates="transactions")
    credit_card = db.relationship("CreditCard")
    category = db.relationship("Category")


class BalanceSnapshot(db.Model):
    """A "before" snapshot of the 12-month Running-Total Extremes window,
    written automatically whenever a balance adjustment is made — see
    specs.md § `balance_snapshots` and "Balance adjustments". Only the
    "before" state is stored; the "after" state is always recoverable from
    the live Running-Total Extremes table or the next snapshot.
    """

    __tablename__ = "balance_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    account_type = db.Column(db.Enum(AccountType), nullable=False)
    credit_card_id = db.Column(
        db.Integer, db.ForeignKey("credit_cards.id"), nullable=True
    )
    window_start_date = db.Column(db.Date, nullable=False)
    window_end_date = db.Column(db.Date, nullable=False)
    min_amount = db.Column(db.Numeric(12, 2), nullable=False)
    min_date = db.Column(db.Date, nullable=False)
    max_amount = db.Column(db.Numeric(12, 2), nullable=False)
    max_date = db.Column(db.Date, nullable=False)

    credit_card = db.relationship("CreditCard")
