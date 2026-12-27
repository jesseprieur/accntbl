import pytest


@pytest.mark.parametrize(
    "value, expected",
    [(42.5, "42.50"), (-13.2, "-13.20"), (0, "0.00"), ("19.995", "20.00")],
)
def test_format(load_js, value, expected):
    call = load_js("currency.js")

    assert call("Currency.format", value) == expected
