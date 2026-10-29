from paper_audit.columns import auto_column_summary, column_is_audited
from paper_audit.export import review_csv
from paper_audit.models import Claim


def test_auto_column_summary_joins_correct_only():
    claims = [
        Claim(column_name="Problem", text="First.", verdict="correct", kind="extract", position=0),
        Claim(column_name="Problem", text="Second.", verdict="wrong", kind="extract", position=1),
        Claim(column_name="Problem", text="Third.", verdict="correct", kind="extract", position=2),
    ]
    assert auto_column_summary(claims, "Problem") == "First. Third."


def test_column_is_audited():
    claims = [
        Claim(column_name="Problem", text="A", verdict="correct", kind="extract", position=0),
        Claim(column_name="Problem", text="B", verdict=None, kind="extract", position=1),
    ]
    assert not column_is_audited(claims, "Problem")
