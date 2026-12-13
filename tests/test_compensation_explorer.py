import pytest

from scout.contracts import Extraction, Posting
from scout.salary import compensation_mentions, observe_pay


@pytest.mark.parametrize("component", ["CTC", "Total compensation", "Stock options", "Bonus"])
def test_package_amount_is_not_a_base_salary(component):
    text = f"{component}: INR 1800000 per year"
    posting = Posting(
        posting_id="one", source_id="one", title="Analyst", description=text,
        salary_min=1800000, salary_max=1800000, salary_predicted=False, salary_currency="INR", salary_period="annual",
    )
    assert compensation_mentions(text)
    result = observe_pay(posting, Extraction(posting_id="one", relevant=True, pay_quote=text), "in")
    assert not result.disclosed and result.annual is None
    assert result.reason == "base_pay_unverified"


def test_separate_bonus_is_not_added_to_explicit_monthly_base():
    text = "Base pay: INR 100000 per month. Bonus: INR 80000 per year."
    posting = Posting(posting_id="one", source_id="one", title="Analyst", description=text)
    result = observe_pay(posting, Extraction(posting_id="one", relevant=True, pay_quote=text), "in")
    assert result.period == "monthly" and result.annual == 1200000
    assert compensation_mentions(text) == ["Bonus"]
