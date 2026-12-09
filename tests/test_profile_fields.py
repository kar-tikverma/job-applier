from jobapplier.applier import _salary_floor, _standard_value
from jobapplier.config import Profile


def profile() -> Profile:
    return Profile(
        first_name="Kartik",
        last_name="Verma",
        email="k@example.com",
        address_line1="H-103, Umang Winter Hills",
        address_line2="Sector 77",
        city="Gurugram",
        state="Haryana",
        postal_code="122004",
        salary_floor_inr=650000,
        bengaluru_salary_floor_inr=800000,
    )


def test_address_lines_are_separate():
    p = profile()
    assert _standard_value(p, "Address Line 1") == "H-103, Umang Winter Hills"
    assert _standard_value(p, "Address Line 2") == "Sector 77"
    assert _standard_value(p, "City") == "Gurugram"
    assert _standard_value(p, "State") == "Haryana"
    assert _standard_value(p, "PIN Code") == "122004"


def test_salary_floor_by_job_location():
    p = profile()
    assert _salary_floor(p, "Gurugram, Haryana, India") == "650000"
    assert _salary_floor(p, "Bangalore, Karnataka, India") == "800000"
    assert _salary_floor(p, "Bengaluru, India") == "800000"


def test_address_line_one_does_not_capture_line_two():
    p = profile()
    assert _standard_value(p, "Address Line 2") != p.address_line1
