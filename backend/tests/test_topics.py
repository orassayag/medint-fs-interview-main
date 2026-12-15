import pytest

from app.topics import detect_topics


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Does temozolomide help in glioblastoma?", ["glioblastoma"]),
        ("Best second-line drug for GBM?", ["glioblastoma"]),
        ("Is temozolomide useful for high grade glioma?", ["glioblastoma"]),
        ("Is metformin first line in type 2 diabetes?", ["type 2 diabetes"]),
        ("SGLT2 inhibitors in T2DM?", ["type 2 diabetes"]),
        ("Do SGLT2 inhibitors help HFrEF?", ["heart failure"]),
        ("Diuretics in heart failure with preserved ejection fraction?", ["heart failure"]),
        ("Early antibiotics in septic shock?", ["sepsis"]),
        ("Steroids for sepsis?", ["sepsis"]),
    ],
)
def test_detects_names_and_abbreviations(question: str, expected: list[str]) -> None:
    assert detect_topics(question) == expected


def test_no_match_returns_empty() -> None:
    assert detect_topics("What helps with headaches?") == []


def test_type_1_diabetes_is_not_type_2() -> None:
    assert detect_topics("Insulin pumps in type 1 diabetes?") == []


def test_two_conditions_return_both() -> None:
    assert detect_topics("SGLT2 inhibitors for type 2 diabetes with heart failure?") == [
        "type 2 diabetes",
        "heart failure",
    ]
