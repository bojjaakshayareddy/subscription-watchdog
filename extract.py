"""Automated tests for the five core behaviours (TC1-TC5 in the report)."""
import json, pathlib, sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import extract, rules
import run_eval
from streamlit.testing.v1 import AppTest

TODAY = date(2026, 12, 8)


def sub(**changes):
    base = {"id": "a1", "name": "FitBand", "price": 256.0, "cycle": "annual",
            "charge_date": "2026-12-15", "status": "active", "kept_on": None}
    return {**base, **changes}


class FakeReply:
    def __init__(self, body): self.body = body
    def raise_for_status(self): pass
    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.body)}]}}]}


def fake_model(body):
    return lambda *a, **k: FakeReply(body)


def test_tc1_trial_date_is_calculated_by_code():
    email = "Welcome to LingoLeap. Your 7-day free trial started on December 8, 2026. Then it is $12.99 per month."
    result, _, _ = extract.read_email(email)
    assert (result["name"], result["price"], result["cycle"]) == ("LingoLeap", 12.99, "monthly")
    assert result["charge_date"] == date(2026, 12, 15)


def test_tc2_made_up_or_unclear_values_are_left_blank():
    email = "Welcome to NewsDaily. Your trial ends January 5. Then $10.00 per month."
    lying = {"is_subscription": True, "service": "NewsDaily", "price_quote": "$0.00 per month",
             "cycle": "monthly", "charge_date_quote": "ends on January 5, 2027"}
    result, reader, _ = extract.read_email(email, "key", post=fake_model(lying))
    assert reader == "AI" and result["price"] is None and result["charge_date"] is None
    assert any("charge date" in w.lower() for w in result["warnings"])


def test_tc3_reminder_levels_and_calendar():
    level = lambda day: rules.urgency(sub(), day, 3)[0]
    assert level(TODAY) == "OK"                       # last safe day is Dec 14
    assert level(date(2026, 12, 11)) == "DUE SOON"
    assert level(date(2026, 12, 14)) == "CANCEL NOW"
    assert level(date(2026, 12, 16)) == "CHECK STATEMENT"
    ics = rules.build_ics(sub(), TODAY, 3)
    assert "DTSTART;VALUE=DATE:20261211" in ics and "DTSTART;VALUE=DATE:20261214" in ics
    assert rules.clamp_remind(0) == 1 and rules.clamp_remind(999) == 14


def test_tc4_advice_never_waves_through_a_big_charge():
    assert rules.suggest(256, "annual", 30, True)[0] == "YOU DECIDE"
    assert rules.suggest(4.99, "monthly", 0, False)[0] == "CANCEL"
    assert rules.suggest(15.99, "monthly", 12, False)[0] == "KEEP"
    kept = sub(cycle="monthly", price=15.99, kept_on="2026-12-15")
    assert rules.effective_charge_date(kept, date(2026, 12, 16)) == date(2027, 1, 15)
    assert rules.effective_charge_date(kept, date(2027, 2, 1)) == date(2027, 1, 15)


def test_tc5_save_cancel_and_money_through_the_real_screen():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    next(b for b in app.button if b.label == "Load sample subscriptions").click().run()
    mark = [b for b in app.button if b.label == "Mark cancelled"]
    assert len(mark) == 3 and all(b.disabled for b in mark)   # cannot mark without confirming
    app.checkbox(key=mark[0].key.replace("x", "c", 1)).check().run()
    app.button(key=mark[0].key).click().run()
    assert not app.exception
    assert len([b for b in app.button if b.label == "Mark cancelled"]) == 2
    assert app.metric[0].value != "$0.00"


def test_card_numbers_never_leave_the_app():
    assert "4111" not in extract.redact("Card 4111 1111 1111 1111, me@x.com")


def test_duplicates_and_past_dates_are_refused():
    problems = rules.validate_new("fit band", 5, "monthly", date(2026, 1, 1), [sub()], TODAY)
    assert len(problems) == 2


def test_accuracy_set_has_no_wrong_values_without_ai():
    assert run_eval.summary(run_eval.run())["stop"] is False


def test_ai_that_quotes_the_start_date_as_charge_date_is_handled():
    email = "Welcome to LingoLeap. Your 7-day free trial started on December 10, 2026. Then it is $12.99 per month."
    raw = {"is_subscription": True, "service": "LingoLeap", "price_quote": "$12.99", "cycle": "monthly",
           "charge_date_quote": "December 10, 2026", "start_date_quote": "December 10, 2026",
           "trial_quote": "7-day"}
    result, reader, _ = extract.read_email(email, "key", post=fake_model(raw))
    assert reader == "AI" and result["charge_date"] == date(2026, 12, 17)
