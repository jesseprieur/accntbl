import datetime

import pytest

from app import create_app
from app.extensions import db
import sqlalchemy.exc

from app.models import (
    AccountType,
    BalanceSnapshot,
    CadenceType,
    Category,
    CheckingAccount,
    CreditCard,
    CreditDueOverride,
    Kind,
    NeedsWantsSavings,
    OccurrenceStatus,
    RecurringSeries,
    Transaction,
    User,
)


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_user_roundtrip(app):
    db.session.add(User(username="anita", password_hash="hashed"))
    db.session.commit()

    user = User.query.filter_by(username="anita").one()
    assert user.password_hash == "hashed"


def test_checking_account_roundtrip(app):
    db.session.add(
        CheckingAccount(
            name="Primary Checking",
            starting_balance="1000.50",
            as_of_date=datetime.date(2026, 7, 19),
        )
    )
    db.session.commit()

    account = CheckingAccount.query.one()
    assert account.starting_balance == 1000.50
    assert account.as_of_date == datetime.date(2026, 7, 19)


def test_credit_card_settings_roundtrip(app):
    db.session.add(
        CreditCard(
            name="Default Credit Card",
            statement_close_day=15,
            payment_due_offset_days=21,
            starting_balance="250.00",
        )
    )
    db.session.commit()

    settings = CreditCard.query.one()
    assert settings.statement_close_day == 15
    assert settings.payment_due_offset_days == 21


def test_credit_card_set_default_unsets_other_cards(app):
    first = CreditCard(
        name="First Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    second = CreditCard(
        name="Second Card",
        is_default=False,
        statement_close_day=15,
        payment_due_offset_days=20,
    )
    db.session.add_all([first, second])
    db.session.commit()

    CreditCard.set_default(second)
    db.session.commit()

    db.session.refresh(first)
    assert first.is_default is False
    assert second.is_default is True
    assert CreditCard.query.filter_by(is_default=True).count() == 1


def test_deletion_blocker_none_when_second_non_default_card_is_unreferenced(app):
    first = CreditCard(
        name="First Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    second = CreditCard(
        name="Second Card",
        is_default=False,
        statement_close_day=15,
        payment_due_offset_days=20,
    )
    db.session.add_all([first, second])
    db.session.commit()

    assert second.deletion_blocker() is None


def test_deletion_blocker_blocks_last_remaining_card(app):
    only_card = CreditCard(
        name="Only Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    db.session.add(only_card)
    db.session.commit()

    assert only_card.deletion_blocker() is not None


def test_deletion_blocker_blocks_default_card_when_others_exist(app):
    first = CreditCard(
        name="First Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    second = CreditCard(
        name="Second Card",
        is_default=False,
        statement_close_day=15,
        payment_due_offset_days=20,
    )
    db.session.add_all([first, second])
    db.session.commit()

    assert first.deletion_blocker() is not None


def test_deletion_blocker_blocks_card_referenced_by_transaction(app):
    first = CreditCard(
        name="First Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    second = CreditCard(
        name="Second Card",
        is_default=False,
        statement_close_day=15,
        payment_due_offset_days=20,
    )
    db.session.add_all([first, second])
    db.session.flush()

    db.session.add(
        Transaction(
            name="Groceries",
            kind=Kind.credit,
            amount="-50.00",
            date=datetime.date(2026, 1, 5),
            credit_card_id=second.id,
        )
    )
    db.session.commit()

    assert second.deletion_blocker() is not None


def test_deletion_blocker_blocks_card_referenced_by_recurring_series(app):
    first = CreditCard(
        name="First Card",
        is_default=True,
        statement_close_day=1,
        payment_due_offset_days=10,
    )
    second = CreditCard(
        name="Second Card",
        is_default=False,
        statement_close_day=15,
        payment_due_offset_days=20,
    )
    db.session.add_all([first, second])
    db.session.flush()

    db.session.add(
        RecurringSeries(
            name="Subscription",
            kind=Kind.credit,
            amount="-9.99",
            cadence_type=CadenceType.monthly,
            start_date=datetime.date(2026, 1, 1),
            credit_card_id=second.id,
        )
    )
    db.session.commit()

    assert second.deletion_blocker() is not None


def test_recurring_series_generated_transaction_is_linked_and_attached(app):
    series = RecurringSeries(
        name="Paycheck",
        kind=Kind.cash,
        amount="2000.00",
        cadence_type=CadenceType.biweekly,
        start_date=datetime.date(2026, 1, 1),
    )
    db.session.add(series)
    db.session.flush()

    occurrence = Transaction(
        name="Paycheck",
        kind=Kind.cash,
        amount="2000.00",
        date=datetime.date(2026, 1, 15),
        recurring_series_id=series.id,
        occurrence_status=OccurrenceStatus.attached,
    )
    db.session.add(occurrence)
    db.session.commit()

    fetched = Transaction.query.one()
    assert fetched.recurring_series.name == "Paycheck"
    assert fetched.occurrence_status == OccurrenceStatus.attached
    assert series.transactions == [fetched]


def test_transaction_and_series_default_to_uncategorized_and_need(app):
    series = RecurringSeries(
        name="Paycheck",
        kind=Kind.cash,
        amount="2000.00",
        cadence_type=CadenceType.biweekly,
        start_date=datetime.date(2026, 1, 1),
    )
    transaction = Transaction(
        name="Groceries",
        kind=Kind.cash,
        amount="-75.25",
        date=datetime.date(2026, 7, 19),
    )
    db.session.add_all([series, transaction])
    db.session.commit()

    uncategorized_id = Category.get_uncategorized().id
    assert series.category_id == uncategorized_id
    assert series.needs_wants_savings == NeedsWantsSavings.need
    assert transaction.category_id == uncategorized_id
    assert transaction.needs_wants_savings == NeedsWantsSavings.need


def test_category_deletion_blocker_blocks_category_referenced_by_transaction(app):
    category = Category(name="Groceries")
    db.session.add(category)
    db.session.flush()
    db.session.add(
        Transaction(
            name="Weekly shop",
            kind=Kind.cash,
            amount="-50.00",
            date=datetime.date(2026, 1, 5),
            category_id=category.id,
        )
    )
    db.session.commit()

    assert category.deletion_blocker() is not None


def test_category_deletion_blocker_allows_unreferenced_category(app):
    category = Category(name="Groceries")
    db.session.add(category)
    db.session.commit()

    assert category.deletion_blocker() is None


def test_category_deletion_blocker_blocks_uncategorized(app):
    assert Category.get_uncategorized().deletion_blocker() is not None


def test_get_balance_adjustment_returns_seeded_permanent_category(app):
    balance_adjustment = Category.get_balance_adjustment()

    assert balance_adjustment is not None
    assert balance_adjustment.name == "Balance Adjustment"
    assert balance_adjustment.is_system is True
    assert balance_adjustment.deletion_blocker() is not None
    # Distinct rows, not aliases of each other.
    assert balance_adjustment.id != Category.get_uncategorized().id


def test_one_off_transaction_has_no_series(app):
    db.session.add(
        Transaction(
            name="Groceries",
            kind=Kind.cash,
            amount="-75.25",
            date=datetime.date(2026, 7, 19),
        )
    )
    db.session.commit()

    transaction = Transaction.query.one()
    assert transaction.recurring_series_id is None
    assert transaction.occurrence_status is None


def test_cash_transaction_and_series_have_no_credit_card_by_default(app):
    db.session.add(
        Transaction(
            name="Groceries",
            kind=Kind.cash,
            amount="-75.25",
            date=datetime.date(2026, 7, 19),
        )
    )
    db.session.add(
        RecurringSeries(
            name="Paycheck",
            kind=Kind.cash,
            amount="2000.00",
            cadence_type=CadenceType.biweekly,
            start_date=datetime.date(2026, 1, 1),
        )
    )
    db.session.commit()

    assert Transaction.query.one().credit_card_id is None
    assert RecurringSeries.query.one().credit_card_id is None


def test_credit_transaction_and_series_link_to_credit_card(app):
    card = CreditCard(
        name="Amex Business",
        is_default=True,
        statement_close_day=10,
        payment_due_offset_days=20,
    )
    db.session.add(card)
    db.session.flush()

    transaction = Transaction(
        name="Office supplies",
        kind=Kind.credit,
        amount="-50.00",
        date=datetime.date(2026, 7, 19),
        credit_card_id=card.id,
    )
    series = RecurringSeries(
        name="Subscription",
        kind=Kind.credit,
        amount="-9.99",
        cadence_type=CadenceType.monthly,
        start_date=datetime.date(2026, 1, 1),
        credit_card_id=card.id,
    )
    db.session.add_all([transaction, series])
    db.session.commit()

    fetched_transaction = Transaction.query.filter_by(name="Office supplies").one()
    fetched_series = RecurringSeries.query.filter_by(name="Subscription").one()
    assert fetched_transaction.credit_card.name == "Amex Business"
    assert fetched_series.credit_card.name == "Amex Business"


def test_credit_due_override_roundtrip(app):
    card = CreditCard(
        name="Amex Business",
        is_default=True,
        statement_close_day=10,
        payment_due_offset_days=20,
    )
    db.session.add(card)
    db.session.flush()

    override = CreditDueOverride(
        credit_card_id=card.id,
        due_date=datetime.date(2026, 2, 9),
        amount="-475.50",
        notes="Included annual fee",
    )
    db.session.add(override)
    db.session.commit()

    fetched = CreditDueOverride.query.one()
    assert fetched.credit_card.name == "Amex Business"
    assert fetched.amount == -475.50
    assert fetched.notes == "Included annual fee"


def test_credit_due_override_unique_on_card_and_due_date(app):
    card = CreditCard(
        name="Amex Business",
        is_default=True,
        statement_close_day=10,
        payment_due_offset_days=20,
    )
    db.session.add(card)
    db.session.flush()

    due_date = datetime.date(2026, 2, 9)
    db.session.add(
        CreditDueOverride(credit_card_id=card.id, due_date=due_date, amount="-475.50")
    )
    db.session.commit()

    db.session.add(
        CreditDueOverride(credit_card_id=card.id, due_date=due_date, amount="-500.00")
    )
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_balance_snapshot_checking_roundtrip(app):
    db.session.add(
        BalanceSnapshot(
            account_type=AccountType.checking,
            window_start_date=datetime.date(2026, 9, 30),
            window_end_date=datetime.date(2027, 9, 30),
            min_amount="-150.25",
            min_date=datetime.date(2026, 11, 1),
            max_amount="2200.00",
            max_date=datetime.date(2027, 2, 15),
        )
    )
    db.session.commit()

    snapshot = BalanceSnapshot.query.one()
    assert snapshot.account_type == AccountType.checking
    assert snapshot.credit_card_id is None
    assert snapshot.min_amount == -150.25
    assert snapshot.max_amount == 2200.00
    assert snapshot.created_at is not None


def test_balance_snapshot_credit_card_roundtrip(app):
    card = CreditCard(
        name="Amex Business",
        is_default=True,
        statement_close_day=10,
        payment_due_offset_days=20,
    )
    db.session.add(card)
    db.session.flush()

    db.session.add(
        BalanceSnapshot(
            account_type=AccountType.credit_card,
            credit_card_id=card.id,
            window_start_date=datetime.date(2026, 9, 30),
            window_end_date=datetime.date(2027, 9, 30),
            min_amount="-500.00",
            min_date=datetime.date(2026, 10, 10),
            max_amount="0.00",
            max_date=datetime.date(2026, 9, 30),
        )
    )
    db.session.commit()

    snapshot = BalanceSnapshot.query.filter_by(account_type=AccountType.credit_card).one()
    assert snapshot.credit_card.name == "Amex Business"
