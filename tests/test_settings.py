import datetime as dt
from decimal import Decimal

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import Category, CheckingAccount, CreditCard, User


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        db.session.add(
            User(username="anita", password_hash=generate_password_hash("secret123"))
        )
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    client = app.test_client()
    client.post("/login", data={"username": "anita", "password": "secret123"})
    return client


def test_settings_index_requires_login(app):
    anon_client = app.test_client()
    response = anon_client.get("/settings/")
    assert response.status_code == 302


def test_settings_index_renders_with_no_data(client):
    response = client.get("/settings/")
    assert response.status_code == 200


def test_create_checking_account(client, app):
    response = client.post(
        "/settings/checking-accounts",
        data={
            "name": "Primary Checking",
            "starting_balance": "1000.50",
            "as_of_date": "2026-07-01",
        },
    )
    assert response.status_code == 302

    with app.app_context():
        account = CheckingAccount.query.filter_by(name="Primary Checking").one()
        assert account.starting_balance == Decimal("1000.50")
        assert account.as_of_date.isoformat() == "2026-07-01"


def test_create_checking_account_rejects_invalid_balance(client, app):
    client.post(
        "/settings/checking-accounts",
        data={
            "name": "Bad Account",
            "starting_balance": "not-a-number",
            "as_of_date": "2026-07-01",
        },
    )

    with app.app_context():
        assert CheckingAccount.query.filter_by(name="Bad Account").one_or_none() is None


def test_update_checking_account(client, app):
    with app.app_context():
        account = CheckingAccount(
            name="Old Name", starting_balance=Decimal("10.00"), as_of_date=dt.date(2026, 1, 1)
        )
        db.session.add(account)
        db.session.commit()
        account_id = account.id

    response = client.post(
        f"/settings/checking-accounts/{account_id}",
        data={
            "name": "New Name",
            "starting_balance": "500.00",
            "as_of_date": "2026-07-01",
        },
    )
    assert response.status_code == 302

    with app.app_context():
        account = CheckingAccount.query.get(account_id)
        assert account.name == "New Name"
        assert account.starting_balance == Decimal("500.00")


def test_delete_checking_account(client, app):
    with app.app_context():
        account = CheckingAccount(
            name="To Delete", starting_balance=Decimal("10.00"), as_of_date=dt.date(2026, 1, 1)
        )
        db.session.add(account)
        db.session.commit()
        account_id = account.id

    response = client.post(f"/settings/checking-accounts/{account_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert CheckingAccount.query.get(account_id) is None


def test_create_credit_card_settings(client, app):
    response = client.post(
        "/settings/credit-cards",
        data={
            "name": "Default Credit Card",
            "statement_close_day": "15",
            "payment_due_offset_days": "20",
            "starting_balance": "250.00",
        },
    )
    assert response.status_code == 302

    with app.app_context():
        settings = CreditCard.query.one()
        assert settings.statement_close_day == 15
        assert settings.payment_due_offset_days == 20
        assert settings.starting_balance == Decimal("250.00")
        assert settings.starting_balance_due_date is not None
        # First card created is automatically the default.
        assert settings.is_default is True


def test_create_credit_card_requires_starting_balance(client, app):
    client.post(
        "/settings/credit-cards",
        data={
            "name": "No Balance Card",
            "statement_close_day": "15",
            "payment_due_offset_days": "20",
        },
    )

    with app.app_context():
        assert CreditCard.query.filter_by(name="No Balance Card").one_or_none() is None


def test_create_credit_card_allows_negative_starting_balance(client, app):
    client.post(
        "/settings/credit-cards",
        data={
            "name": "Mid-Cycle Card",
            "statement_close_day": "15",
            "payment_due_offset_days": "20",
            "starting_balance": "-75.25",
        },
    )

    with app.app_context():
        card = CreditCard.query.filter_by(name="Mid-Cycle Card").one()
        assert card.starting_balance == Decimal("-75.25")


def test_create_second_credit_card_is_not_default_by_default(client, app):
    with app.app_context():
        db.session.add(
            CreditCard(
                name="First Card",
                is_default=True,
                statement_close_day=1,
                payment_due_offset_days=10,
            )
        )
        db.session.commit()

    client.post(
        "/settings/credit-cards",
        data={
            "name": "Second Card",
            "statement_close_day": "15",
            "payment_due_offset_days": "20",
            "starting_balance": "0.00",
        },
    )

    with app.app_context():
        second = CreditCard.query.filter_by(name="Second Card").one()
        assert second.is_default is False
        assert CreditCard.query.filter_by(is_default=True).count() == 1


def test_update_credit_card_settings(client, app):
    with app.app_context():
        card = CreditCard(
            name="Old Card",
            is_default=True,
            statement_close_day=1,
            payment_due_offset_days=10,
            starting_balance=Decimal("0.00"),
        )
        db.session.add(card)
        db.session.commit()
        card_id = card.id

    client.post(
        f"/settings/credit-cards/{card_id}",
        data={
            "name": "Updated Card",
            "statement_close_day": "20",
            "payment_due_offset_days": "25",
            "starting_balance": "100.00",
        },
    )

    with app.app_context():
        assert CreditCard.query.count() == 1
        settings = CreditCard.query.one()
        assert settings.name == "Updated Card"
        assert settings.statement_close_day == 20
        # Immutable after creation: the posted "100.00" must be ignored.
        assert settings.starting_balance == Decimal("0.00")


def test_set_default_credit_card(client, app):
    with app.app_context():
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
        first_id, second_id = first.id, second.id

    response = client.post(f"/settings/credit-cards/{second_id}/set-default")
    assert response.status_code == 302

    with app.app_context():
        assert CreditCard.query.get(first_id).is_default is False
        assert CreditCard.query.get(second_id).is_default is True


def test_delete_credit_card_blocks_last_remaining_card(client, app):
    with app.app_context():
        card = CreditCard(
            name="Only Card",
            is_default=True,
            statement_close_day=1,
            payment_due_offset_days=10,
        )
        db.session.add(card)
        db.session.commit()
        card_id = card.id

    response = client.post(f"/settings/credit-cards/{card_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert CreditCard.query.get(card_id) is not None


def test_delete_credit_card_removes_unreferenced_non_default_card(client, app):
    with app.app_context():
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
        second_id = second.id

    response = client.post(f"/settings/credit-cards/{second_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert CreditCard.query.get(second_id) is None


def test_delete_credit_card_blocks_current_default_when_others_exist(client, app):
    with app.app_context():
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
        first_id = first.id

    response = client.post(f"/settings/credit-cards/{first_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert CreditCard.query.get(first_id) is not None


def test_delete_credit_card_blocks_card_referenced_by_transaction(client, app):
    from app.models import Kind, Transaction

    with app.app_context():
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
        db.session.add(
            Transaction(
                name="Groceries",
                kind=Kind.credit,
                amount=Decimal("-50.00"),
                date=dt.date(2026, 1, 5),
                credit_card_id=second.id,
            )
        )
        db.session.commit()
        second_id = second.id

    response = client.post(f"/settings/credit-cards/{second_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert CreditCard.query.get(second_id) is not None


def test_credit_card_settings_rejects_invalid_close_day(client, app):
    client.post(
        "/settings/credit-cards",
        data={
            "name": "Default Credit Card",
            "statement_close_day": "40",
            "payment_due_offset_days": "20",
        },
    )

    with app.app_context():
        assert CreditCard.query.first() is None


def test_only_system_categories_are_seeded_by_default(app):
    with app.app_context():
        assert {c.name for c in Category.query.all()} == {
            "Uncategorized",
            "Balance Adjustment",
        }
        assert all(c.is_system for c in Category.query.all())


def test_create_category(client, app):
    response = client.post("/settings/categories", data={"name": "Groceries"})
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.filter_by(name="Groceries").one() is not None


def test_create_category_rejects_duplicate_name(client, app):
    client.post("/settings/categories", data={"name": "Groceries"})
    client.post("/settings/categories", data={"name": "Groceries"})

    with app.app_context():
        assert Category.query.filter_by(name="Groceries").count() == 1


def test_delete_category_referenced_by_transaction_is_blocked(client, app):
    from app.models import Kind, Transaction

    with app.app_context():
        category = Category(name="Groceries")
        db.session.add(category)
        db.session.commit()
        db.session.add(
            Transaction(
                name="Weekly shop",
                kind=Kind.cash,
                amount=Decimal("-50.00"),
                date=dt.date(2026, 1, 5),
                category_id=category.id,
            )
        )
        db.session.commit()
        category_id = category.id

    response = client.post(f"/settings/categories/{category_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.get(category_id) is not None


def test_delete_unreferenced_category_removes_it(client, app):
    with app.app_context():
        category = Category(name="Groceries")
        db.session.add(category)
        db.session.commit()
        category_id = category.id

    response = client.post(f"/settings/categories/{category_id}/delete")
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.get(category_id) is None


def test_create_category_with_valid_icon_persists_it(client, app):
    response = client.post(
        "/settings/categories", data={"name": "Groceries", "icon": "bi-cart"}
    )
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.filter_by(name="Groceries").one().icon == "bi-cart"


def test_create_category_rejects_invalid_icon(client, app):
    response = client.post(
        "/settings/categories", data={"name": "Groceries", "icon": "bi-not-a-real-icon"}
    )
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.filter_by(name="Groceries").first() is None


def test_create_category_without_icon_defaults_to_none(client, app):
    client.post("/settings/categories", data={"name": "Groceries"})

    with app.app_context():
        assert Category.query.filter_by(name="Groceries").one().icon is None


def test_update_category_changes_name_and_icon(client, app):
    with app.app_context():
        category = Category(name="Groceries")
        db.session.add(category)
        db.session.commit()
        category_id = category.id

    response = client.post(
        f"/settings/categories/{category_id}",
        data={"name": "Food", "icon": "bi-cup-hot"},
    )
    assert response.status_code == 302

    with app.app_context():
        updated = Category.query.get(category_id)
        assert updated.name == "Food"
        assert updated.icon == "bi-cup-hot"


def test_update_category_rejects_duplicate_name(client, app):
    with app.app_context():
        db.session.add(Category(name="Groceries"))
        other = Category(name="Food")
        db.session.add(other)
        db.session.commit()
        other_id = other.id

    response = client.post(
        f"/settings/categories/{other_id}", data={"name": "Groceries"}
    )
    assert response.status_code == 302

    with app.app_context():
        assert Category.query.get(other_id).name == "Food"
