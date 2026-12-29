import pytest

from app.services.export import safe_text


@pytest.mark.parametrize(
    "text",
    [
        "=1+1",
        "+1",
        "-1",
        "@SUM(A1)",
        "\t=1",
        "\r=1",
        "\n=1",
        "  =1",
        "＝1",
        "＋1",
        "－1",
        "＠1",
        "\u00a0=1",
    ],
)
def test_text_that_looks_like_a_formula_is_neutralised(text):
    assert safe_text(text) == f"'{text}"


@pytest.mark.parametrize("text", ["Main road", "A=B", "5-1", "'quoted", "පාර", ""])
def test_other_text_is_unchanged(text):
    assert safe_text(text) == text
