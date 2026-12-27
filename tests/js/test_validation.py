import pytest

BASE = {"name": "Groceries", "date": "2026-07-25", "cash_amount": "12.34", "credit_amount": ""}

DATE_ERROR = "Date must be a valid YYYY-MM-DD date."


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({}, None),
        ({"cash_amount": "", "credit_amount": "-5.00"}, None),
        ({"name": ""}, "Name is required."),
        ({"name": "   "}, "Name is required."),
        ({"date": ""}, DATE_ERROR),
        ({"date": "07/25/2026"}, DATE_ERROR),
        ({"cash_amount": "", "credit_amount": ""}, "Amount is required."),
        (
            {"cash_amount": "12.34", "credit_amount": "5.00"},
            "Enter an amount in only one of Cash or Credit, not both.",
        ),
        ({"cash_amount": "not-a-number"}, "Cash amount must be a number."),
        (
            {"cash_amount": "", "credit_amount": "not-a-number"},
            "Credit amount must be a number.",
        ),
    ],
)
def test_validate_transaction_edit(load_js, overrides, expected):
    call = load_js("validation.js")

    assert call("Validation.validateTransactionEdit", {**BASE, **overrides}) == expected


# The Edit Transaction/Edit Occurrence modals (table.js) collect a single Kind
# toggle + Amount field, then map it onto the cash_amount/credit_amount shape
# this validator expects before submitting.
@pytest.mark.parametrize(
    "kind, amount, expected",
    [
        ("cash", "12.34", None),
        ("credit", "-5.00", None),
        ("cash", "", "Amount is required."),
        ("cash", "not-a-number", "Cash amount must be a number."),
    ],
)
def test_validate_modal_values(load_js, kind, amount, expected):
    call = load_js("validation.js")
    values = {
        **BASE,
        "cash_amount": amount if kind == "cash" else "",
        "credit_amount": amount if kind == "credit" else "",
    }

    assert call("Validation.validateTransactionEdit", values) == expected
