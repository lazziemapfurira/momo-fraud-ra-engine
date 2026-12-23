"""Click through the online demo the way a visitor would (needs streamlit installed)."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[2] / "demo" / "app.py")


@pytest.fixture()
def app():
    page = AppTest.from_file(APP, default_timeout=60).run()
    assert not page.exception
    return page


def test_normal_payment_is_allowed_and_frauds_are_not(app):
    assert "ALLOW" in app.success[0].value
    examples = app.selectbox(key="example").options
    for example in examples[1:]:
        app.selectbox(key="example").select(example).run()
        assert not app.exception
        flagged = [m.value for m in (*app.warning, *app.error)]
        assert any("REVIEW" in m or "BLOCK" in m for m in flagged), example


def test_checking_an_alert_removes_it_from_the_queue(app):
    before = int(app.metric[1].value)
    next(b for b in app.button if b.label == "This is fraud").click().run()
    assert not app.exception
    assert int(app.metric[1].value) == before - 1


def test_amount_above_balance_is_explained(app):
    app.number_input(key="amount").set_value(500.0).run()
    assert not app.exception
    assert "more than the balance" in app.warning[0].value
