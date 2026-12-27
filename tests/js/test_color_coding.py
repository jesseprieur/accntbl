import pytest


@pytest.fixture
def call(load_js):
    return load_js("currency.js", "color_coding.js")


@pytest.mark.parametrize(
    "value, expected",
    [
        (42.5, "tx-amount-positive"),
        (-13.2, "tx-amount-negative"),
        (0, ""),
        (None, ""),
        ("", ""),
    ],
)
def test_amount_class(call, value, expected):
    assert call("ColorCoding.amountClass", value) == expected


@pytest.mark.parametrize(
    "is_negative, expected", [(True, "running-total-negative"), (False, "")]
)
def test_running_total_class(call, is_negative, expected):
    assert call("ColorCoding.runningTotalClass", is_negative) == expected


@pytest.mark.parametrize(
    "row, expected",
    [
        ({"recurring_series_id": 1, "occurrence_status": "attached"}, "series-attached-row"),
        ({"recurring_series_id": 1, "occurrence_status": "detached"}, "tx-detached-row"),
        ({"recurring_series_id": None, "occurrence_status": "attached"}, "tx-single-row"),
        ({"recurring_series_id": None, "occurrence_status": None}, "tx-single-row"),
        ({"recurring_series_id": 1, "occurrence_status": "skipped"}, ""),
        ({"recurring_series_id": None, "is_virtual": True}, ""),
        (None, ""),
    ],
)
def test_row_border_class(call, row, expected):
    assert call("ColorCoding.rowBorderClass", row) == expected
