import pytest

from jobapplier.guard import ProtectedCompanyError, assert_may_auto_submit, is_protected


@pytest.mark.parametrize(
    "company,url",
    [
        ("google", "https://careers.google.com/jobs/1"),
        ("amazon", "https://boards.greenhouse.io/amazon/jobs/1"),
        ("Amazon Web Services", ""),
        ("aws", ""),
        ("microsoft", ""),
        ("linkedin", ""),
        ("blackrock", ""),
        ("netflix", ""),
        ("meta", ""),
        ("facebook", ""),
        ("apple", ""),
        ("Meta-Platforms", ""),
        ("somecompany", "https://jobs.apple.com/en-in/details/1"),
    ],
)
def test_top_companies_protected(company, url):
    assert is_protected(company, url)


@pytest.mark.parametrize("company", ["stripe", "metabase", "pineapple-software", "applied-intuition", "ramp"])
def test_other_companies_not_protected(company):
    assert not is_protected(company, "https://jobs.lever.co/" + company)


def test_extra_can_only_add():
    assert is_protected("acme", "", extra=["acme"])
    assert is_protected("google", "", extra=[])  # cannot be removed


def test_auto_submit_blocked_for_protected_even_if_enabled():
    with pytest.raises(ProtectedCompanyError):
        assert_may_auto_submit("google", "", [], auto_submit_enabled=True)


def test_auto_submit_blocked_when_disabled():
    with pytest.raises(ProtectedCompanyError):
        assert_may_auto_submit("stripe", "", [], auto_submit_enabled=False)


def test_auto_submit_allowed_for_normal_company_when_enabled():
    assert_may_auto_submit("stripe", "", [], auto_submit_enabled=True)
