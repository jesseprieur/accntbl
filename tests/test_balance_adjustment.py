import datetime as dt
from decimal import Decimal

import pytest

from app import create_app
from app.extensions import db
from app.models import (
    AccountType,
    BalanceSnapshot,
    CheckingAccount,
    CreditCard,
    Kind,
    OccurrenceStatus,
    Transaction,
)
from app.services.balance_adjustment import (
    adjust_checking_balance,
    adjust_credit_card_balance,
    compute_checking_balance,
    compute_credit_card_balance,
)


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_compute_checking_balance_pools_all_accounts(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        db.session.add(CheckingAccount(name="A", starting_balance=Decimal("100"), as_of_date=today))
        db.session.add(CheckingAccount(name="B", starting_balance=Decimal("50"), as_of_date=today))
        db.session.add(
            Transaction(name="Paycheck", kind=Kind.cash, amount=Decimal("200"), date=today)
        )
        db.session.add(
            Transaction(
                name="Future expense", kind=Kind.cash, amount=Decimal("-999"), date=today + dt.timedelta(days=5)
            )
        )
        db.session.commit()

        balance = compute_checking_balance(today)

        # 100 + 50 + 200 = 350; the future expense must not be included.
        assert balance == Decimal("350")


def test_compute_checking_balance_excludes_skipped(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        db.session.add(CheckingAccount(name="A", starting_balance=Decimal("0"), as_of_date=today))
        db.session.add(
            Transaction(
                name="Skipped",
                kind=Kind.cash,
                amount=Decimal("-500"),
                date=today,
                occurrence_status=OccurrenceStatus.skipped,
            )
        )
        db.session.commit()

        assert compute_checking_balance(today) == Decimal("0")


def test_compute_credit_card_balance_sums_credit_transactions_to_date(app):
    with app.app_context():
        today = dt.date(2026, 6, 15)
        card = CreditCard(
            name="Visa",
            is_default=True,
            statement_close_day=1,
            payment_due_offset_days=20,
            starting_balance=Decimal("100"),
        )
        db.session.add(card)
        db.session.flush()
        db.session.add(
            Transaction(
                name="Groceries", kind=Kind.credit, amount=Decimal("-40"), date=today, credit_card_id=card.id
            )
        )
        db.session.add(
            Transaction(
                name="Future spend",
                kind=Kind.credit,
                amount=Decimal("-10"),
                date=today + dt.timedelta(days=1),
                credit_card_id=card.id,
            )
        )
        db.session.add(
            Transaction(
                name="Skipped",
                kind=Kind.credit,
                amount=Decimal("-999"),
                date=today,
                credit_card_id=card.id,
                occurrence_status=OccurrenceStatus.skipped,
            )
        )
        db.session.commit()

        balance = compute_credit_card_balance(card, today)

        # 100 - 40 = 60; future spend and the skipped row are excluded.
        assert balance == Decimal("60")


def test_adjust_checking_balance_writes_snapshot_and_transaction(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        db.session.add(CheckingAccount(name="A", starting_balance=Decimal("100"), as_of_date=today))
        db.session.commit()

        transaction = adjust_checking_balance(Decimal("150"), today=today)
        db.session.commit()

        assert transaction is not None
        assert transaction.kind == Kind.cash
        assert transaction.amount == Decimal("50")
        assert transaction.date == today
        assert transaction.credit_card_id is None
        assert transaction.category.name == "Balance Adjustment"

        snapshot = BalanceSnapshot.query.one()
        assert snapshot.account_type == AccountType.checking
        assert snapshot.credit_card_id is None
        assert snapshot.window_start_date == today
        assert snapshot.window_end_date == dt.date(2027, 6, 1)


def test_adjust_checking_balance_is_noop_when_delta_is_zero(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        db.session.add(CheckingAccount(name="A", starting_balance=Decimal("100"), as_of_date=today))
        db.session.commit()

        transaction = adjust_checking_balance(Decimal("100"), today=today)

        assert transaction is None
        assert Transaction.query.count() == 0
        assert BalanceSnapshot.query.count() == 0


def test_adjust_credit_card_balance_writes_snapshot_and_transaction(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        card = CreditCard(
            name="Visa",
            is_default=True,
            statement_close_day=1,
            payment_due_offset_days=20,
            starting_balance=Decimal("100"),
        )
        db.session.add(card)
        db.session.commit()

        transaction = adjust_credit_card_balance(card, Decimal("130"), today=today)
        db.session.commit()

        assert transaction is not None
        assert transaction.kind == Kind.credit
        assert transaction.amount == Decimal("30")
        assert transaction.credit_card_id == card.id
        assert transaction.category.name == "Balance Adjustment"

        snapshot = BalanceSnapshot.query.one()
        assert snapshot.account_type == AccountType.credit_card
        assert snapshot.credit_card_id == card.id


def test_adjust_credit_card_balance_is_noop_when_delta_is_zero(app):
    with app.app_context():
        today = dt.date(2026, 6, 1)
        card = CreditCard(
            name="Visa",
            is_default=True,
            statement_close_day=1,
            payment_due_offset_days=20,
            starting_balance=Decimal("100"),
        )
        db.session.add(card)
        db.session.commit()

        transaction = adjust_credit_card_balance(card, Decimal("100"), today=today)

        assert transaction is None
        assert Transaction.query.count() == 0
        assert BalanceSnapshot.query.count() == 0
