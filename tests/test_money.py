import pytest

from hello60.money import format_inr, parse_money, to_monthly

CASES = [
    ("15k", 15_000, None, False),
    ("15,000", 15_000, None, False),
    ("₹15000", 15_000, None, False),
    ("1.5L", 1_50_000, None, False),
    ("1.5 lakh", 1_50_000, None, False),
    ("dedh lakh", 1_50_000, None, False),
    ("sava lakh", 1_25_000, None, False),
    ("dhai lakh", 2_50_000, None, False),
    ("12,50,000", 12_50_000, None, False),
    ("2 cr", 2_00_00_000, None, False),
    ("1.2 crore", 1_20_00_000, None, False),
    ("18 LPA", 18_00_000, "year", False),
    ("9 lakh a year", 9_00_000, "year", False),
    ("45k per month", 45_000, "month", False),
    ("50 hazar", 50_000, None, False),
    ("20-25k", 22_500, None, True),
    ("1.5", 2, None, True),
    ("0", 0, None, False),
]


@pytest.mark.parametrize("text,rupees,period,confirm", CASES)
def test_parse(text, rupees, period, confirm):
    m = parse_money(text)
    assert m.rupees == rupees
    assert m.period == period
    assert m.needs_confirm == confirm


@pytest.mark.parametrize("bad", ["", "abc", "5 dollars", "1.2.3"])
def test_bad(bad):
    with pytest.raises(ValueError):
        parse_money(bad)


def test_format():
    assert format_inr(1250000) == "₹12,50,000"
    assert format_inr(999) == "₹999"
    assert format_inr(10000000) == "₹1,00,00,000"


def test_yearly_to_monthly():
    assert to_monthly(parse_money("9 lakh a year")) == 75_000
    assert to_monthly(parse_money("40k")) == 40_000
