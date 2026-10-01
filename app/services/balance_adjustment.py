"""Reconcile the computed checking or credit-card balance against a
user-entered actual balance. See specs.md's "Balance adjustments" section.

Shared by the `checking_accounts` and `credit_cards` blueprints' "Update
Balance" action, implemented once here instead of each reimplementing the
compute/diff/snapshot/write flow.
"""
from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models import (
    AccountType,
    BalanceSnapshot,
    Category,
    CheckingAccount,
    CreditCard,
    CreditDueOverride,
    Kind,
    OccurrenceStatus,
    Transaction,
)
from app.services.running_total import compute_running_total
from app.services.statistics import compute_running_total_extremes


def compute_checking_balance(today):
    """Return the pooled checking running total as of `today` (specs.md's
    "Balance adjustments" § 2, "Checking" — cash transactions aren't tied to
    a specific account, so this is pooled across all `checking_accounts`).
    """
    checking_accounts = CheckingAccount.query.all()
    transactions = Transaction.query.filter(Transaction.date <= today).all()
    credit_cards = CreditCard.query.all()
    credit_due_overrides = CreditDueOverride.query.all()

    range_start = min([t.date for t in transactions] + [today])
    ledger = compute_running_total(
        checking_accounts,
        transactions,
        credit_cards,
        range_start,
        today,
        include_month_end=False,
        credit_due_overrides=credit_due_overrides,
    )
    if not ledger:
        return sum((a.starting_balance for a in checking_accounts), Decimal("0"))
    return ledger[-1].running_total


def compute_credit_card_balance(card, today):
    """Return the amount currently owed on `card` as of `today` (specs.md's
    "Balance adjustments" § 2, "Credit card") — `starting_balance` plus the
    sum of `amount` on this card's kind=credit transactions dated on or
    before today, excluding skipped rows.
    """
    card_transactions = (
        Transaction.query.filter_by(credit_card_id=card.id, kind=Kind.credit)
        .filter(Transaction.date <= today)
        .all()
    )
    spent = sum(
        (t.amount for t in card_transactions if t.occurrence_status != OccurrenceStatus.skipped),
        Decimal("0"),
    )
    return card.starting_balance + spent


def _write_balance_snapshot(account_type, credit_card_id, today):
    """Write the `balance_snapshots` "before" row for an adjustment: the
    12-month Running-Total Extremes window as it stood immediately before
    this change (specs.md's `balance_snapshots` data model and "Balance
    adjustments" § 4).
    """
    checking_accounts = CheckingAccount.query.all()
    transactions = Transaction.query.all()
    credit_cards = CreditCard.query.all()
    credit_due_overrides = CreditDueOverride.query.all()

    extremes = compute_running_total_extremes(
        checking_accounts, transactions, credit_cards, today, credit_due_overrides=credit_due_overrides
    )
    window = next(w for w in extremes if w.months == 12)

    snapshot = BalanceSnapshot(
        account_type=account_type,
        credit_card_id=credit_card_id,
        window_start_date=today,
        window_end_date=window.window_end,
        min_amount=window.min_value,
        min_date=window.min_date,
        max_amount=window.max_value,
        max_date=window.max_date,
    )
    db.session.add(snapshot)
    return snapshot


def adjust_checking_balance(entered_balance, today=None):
    """Reconcile the pooled checking balance against `entered_balance`.

    Writes a `balance_snapshots` "before" row and a one-off kind=cash
    adjustment transaction dated `today`, tagged with the seeded `Balance
    Adjustment` category (specs.md's "Balance adjustments"). Returns the
    created `Transaction`, or `None` if `entered_balance` already matches the
    computed balance (nothing to reconcile) — the caller is responsible for
    `db.session.commit()`.
    """
    today = today or date.today()
    delta = entered_balance - compute_checking_balance(today)
    if delta == 0:
        return None

    _write_balance_snapshot(AccountType.checking, None, today)

    transaction = Transaction(
        name="Balance Adjustment",
        kind=Kind.cash,
        amount=delta,
        date=today,
        category_id=Category.get_balance_adjustment().id,
    )
    db.session.add(transaction)
    return transaction


def adjust_credit_card_balance(card, entered_balance, today=None):
    """Reconcile `card`'s balance against `entered_balance`.

    Writes a `balance_snapshots` "before" row and a one-off kind=credit
    adjustment transaction dated `today` against `card`, tagged with the
    seeded `Balance Adjustment` category (specs.md's "Balance adjustments").
    Returns the created `Transaction`, or `None` if `entered_balance` already
    matches the computed balance — the caller is responsible for
    `db.session.commit()`.
    """
    today = today or date.today()
    delta = entered_balance - compute_credit_card_balance(card, today)
    if delta == 0:
        return None

    _write_balance_snapshot(AccountType.credit_card, card.id, today)

    transaction = Transaction(
        name="Balance Adjustment",
        kind=Kind.credit,
        amount=delta,
        date=today,
        credit_card_id=card.id,
        category_id=Category.get_balance_adjustment().id,
    )
    db.session.add(transaction)
    return transaction
