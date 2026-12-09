import pytest

from jobapplier import demographics
from jobapplier.config import Demographics, Profile
from jobapplier.sources import is_india


def profile(**demo) -> Profile:
    return Profile(first_name="A", last_name="B", email="a@b.c", demographics=Demographics(**demo))


@pytest.mark.parametrize(
    "loc,expected",
    [
        ("Bengaluru, Karnataka, India", True),
        ("Pune", True),
        ("Hyderabad; Remote", True),
        ("Gurugram, Haryana", True),
        ("India - Remote", True),
        ("Remote", False),
        ("Remote - US", False),
        ("San Francisco, CA", False),
        ("London, UK", False),
        ("", False),
        ("Indianapolis, IN", False),
    ],
)
def test_is_india(loc, expected):
    assert is_india(loc) is expected


def test_race_picks_asian_option():
    p = profile(race="Asian")
    opts = ["White", "Black or African American", "Asian (Not Hispanic or Latino)", "Two or More Races"]
    assert demographics.answer(p, "Race", opts) == "Asian (Not Hispanic or Latino)"


def test_veteran_not_a_veteran():
    p = profile(veteran_status="not a veteran")
    opts = [
        "I identify as one or more of the classifications of protected veteran",
        "I am not a protected veteran",
        "I don't wish to answer",
    ]
    assert demographics.answer(p, "Veteran Status", opts) == "I am not a protected veteran"


def test_gender_male_does_not_match_female():
    p = profile(gender="male")
    assert demographics.answer(p, "Gender", ["Female", "Male", "Decline to self identify"]) == "Male"


def test_disability_no():
    p = profile(disability_status="no")
    opts = [
        "Yes, I have a disability, or have had one in the past",
        "No, I do not have a disability and have not had one in the past",
        "I do not want to answer",
    ]
    assert demographics.answer(p, "Disability Status", opts).startswith("No, I do not")


def test_decline_option():
    p = profile(gender="decline")
    assert demographics.answer(p, "Gender", ["Male", "Female", "Decline to self identify"]) == "Decline to self identify"


def test_unset_value_left_for_human():
    p = profile()
    assert demographics.answer(p, "Gender", ["Male", "Female"]) is None
    assert demographics.answer(p, "Are you Hispanic/Latino?", ["Yes", "No"]) is None


def test_hispanic_no():
    p = profile(hispanic_latino="no")
    assert demographics.answer(p, "Are you Hispanic/Latino?", ["Yes", "No", "Decline"]) == "No"


def test_non_self_id_question_not_handled():
    assert demographics.answer(profile(race="Asian"), "Why do you want this job?", None) is None
