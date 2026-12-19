"""Property tests for two checks added on Dec 19 (INVARIANTS.md rules 1 and 3).

* The model's transaction date is kept only if the message itself gives it; a date the customer wrote out
  that is far from the matched payment stops a "no".
* A model-written answer or letter is kept only if the cited text supports every sentence: no denying what
  the clause says, no swapping business days for calendar days, no quoting a clause on another subject.
"""

import json
import re
from datetime import date, timedelta
from pathlib import Path

from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from dispute_desk.agent.agent import _date_conflict
from dispute_desk.agent.draft import write_letter
from dispute_desk.agent.extract import Extraction, LLMExtractor, date_supported
from dispute_desk.agent.match import rank
from dispute_desk.agent.models import ScriptedModel
from dispute_desk.agent.policy import Decision
from dispute_desk.agent.support import support_problems
from dispute_desk.rag.text import tokenize

ROOT = Path(__file__).resolve().parents[1]
TO_AR = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
             "ديسمبر"]


def _clauses() -> dict[str, str]:
    out = {}
    for f, tag in (("cardholder_terms.md", "DB-CT"), ("cardholder_terms_ar.md", "DB-CT-AR")):
        text = (ROOT / "data/corpus/bank" / f).read_text(encoding="utf-8")
        out |= {f"{tag} {n}": body for n, body in re.findall(rf"### {tag} ([\d.]+)[^\n]*\n(.+?)\n", text)}
    return out


CLAUSES = _clauses()
EN = {k: v for k, v in CLAUSES.items() if not k.startswith("DB-CT-AR")}
SENTENCES = [(k, s.strip()) for k, v in CLAUSES.items() for s in re.split(r"(?<=[.؟])\s+", v) if len(s.split()) >= 5]


# ------------------------------------------------------------------ dates

def render(d: date, how: str, arabic_digits: bool) -> str:
    text = {"iso": d.isoformat(), "dmy": f"{d.day}/{d.month}/{d.year}", "dotted": f"{d.day}.{d.month}.{d.year}",
            "day_month": f"{d.day} {MONTHS[d.month - 1]} {d.year}", "month_day": f"{MONTHS[d.month - 1]} {d.day}, {d.year}",
            "arabic": f"{d.day} {AR_MONTHS[d.month - 1]} {d.year}"}[how]
    return text.translate(TO_AR) if arabic_digits else text


received_dates = st.dates(date(2026, 2, 1), date(2027, 12, 31))
formats = st.sampled_from(["iso", "dmy", "dotted", "day_month", "month_day", "arabic"])
UNAMBIGUOUS = {"iso", "day_month", "month_day", "arabic"}


def _model_date(body: str, received: date, model_date: date | None) -> str | None:
    reply = json.dumps({"intent": "unauthorised", "txn_date": model_date.isoformat() if model_date else None,
                        "merchant_text": "Desert Gadgets", "summary": "s"})
    return LLMExtractor(ScriptedModel([reply])).extract(body, received).txn_date


@given(received_dates, st.integers(0, 300), formats, st.booleans(), st.integers(-400, 400))
@example(date(2026, 12, 1), 19, "day_month", False, 3)
@settings(max_examples=500, deadline=None)
def test_model_date_is_kept_only_when_the_message_gives_it(received, back, how, arabic, shift):
    d = received - timedelta(days=back)
    body = f"I did not make the payment to Desert Gadgets on {render(d, how, arabic)}, please help"
    assert _model_date(body, received, d) == d.isoformat()          # the date the customer wrote: kept
    if shift and how in UNAMBIGUOUS:
        wrong = d + timedelta(days=shift)
        assert _model_date(body, received, wrong) != wrong.isoformat()  # any other date: not trusted


@given(received_dates, st.integers(-400, 30), st.sampled_from([
    "I never made this payment to Desert Gadgets", "ما سويت هذي العملية", "please refund AED 12.50 and 3.11",
    "my card ending 1225 was charged", "Order number 12/11B never arrived"]))
@settings(max_examples=300, deadline=None)
def test_a_date_the_message_doesnt_give_is_dropped(received, off, body):
    invented = received - timedelta(days=off)
    assume(not date_supported(invented, body, received))  # "12/11" in an order number can read as a date
    assert _model_date(body, received, invented) != invented.isoformat()


@given(received_dates, st.integers(0, 200))
@settings(max_examples=200, deadline=None)
def test_an_invented_date_never_counts_as_date_evidence(received, back):
    posted = received - timedelta(days=back)
    body = "I never made this payment to Desert Gadgets"
    ex = Extraction(intent="unauthorised", txn_date=_model_date(body, received, posted))
    cand = {"txn_id": "T1", "amount": "100.00", "billing_amount_aed": "100.00", "merchant_name": "Desert Gadgets",
            "descriptor": "DESERT GADGETS DXB", "post_date": posted.isoformat(), "last4": "4242"}
    assert "date matches" not in rank([cand], ex, body, received).reasons


@given(received_dates, st.integers(0, 200), st.integers(-60, 60), formats)
@settings(max_examples=400, deadline=None)
def test_a_written_date_far_from_the_matched_payment_is_a_conflict(received, back, gap, how):
    said = received - timedelta(days=back)
    txn = {"post_date": (said + timedelta(days=gap)).isoformat()}
    body = f"Charged on {render(said, how, False)} by a shop I don't know"
    conflict = _date_conflict(Extraction(txn_date=said.isoformat()), txn, body, received)
    assert bool(conflict) == (abs(gap) > 14)


@given(received_dates, st.integers(15, 200), st.sampled_from(["last week", "a few days ago", "yesterday",
                                                              "الأسبوع الماضي", "on Monday"]))
def test_relative_words_never_make_a_conflict(received, gap, phrase):
    """'The shop promised a refund last week' dates the promise, not the payment."""
    said = received - timedelta(days=7)
    txn = {"post_date": (said - timedelta(days=gap)).isoformat()}
    assert _date_conflict(Extraction(txn_date=said.isoformat()), txn, f"refund promised {phrase}", received) is None


# ------------------------------------------------------------------ clause supports the answer

polite = st.sampled_from(["", "Thank you for your question. ", "According to our card terms: ", "شكراً لسؤالك. "])
closing = st.sampled_from(["", " A colleague will reply if you have more questions.", " مع التحية."])


@given(st.sampled_from(SENTENCES), polite, closing)
@settings(max_examples=400)
def test_a_faithful_quote_is_always_supported(item, before, after):
    """Quoting the cited clause, with polite words around it, is never rejected (English and Arabic)."""
    key, sent = item
    assert support_problems(f"{before}{sent}{after}", [CLAUSES[key]]) == []


NEGATE = [(r"\bwill\b", "will not"), (r"\bcan\b", "cannot"), (r"\bis\b", "is not"), (r"\bare\b", "are not"),
          (r"\bmay\b", "may not"), (r"\bYou have\b", "You do not have"), (r"\bWe (\w+)", r"We do not \1")]


DENIALS = [(k, re.sub(pat, rep, s, count=1)) for k, s in SENTENCES
           if k in EN and not re.search(r"\b(?:not|cannot|never)\b", s)
           for pat, rep in NEGATE if re.search(pat, s)]


@given(st.sampled_from(DENIALS), polite)
@settings(max_examples=300)
def test_denying_what_the_clause_says_is_rejected(item, before):
    key, flipped = item
    assert support_problems(before + flipped, [CLAUSES[key]]), flipped


@given(st.sampled_from([(k, s) for k, s in SENTENCES if k in EN and re.search(r"\b(?:not|cannot|never)\b", s)]))
@settings(max_examples=200)
def test_dropping_the_clauses_negation_is_rejected(item):
    key, sent = item
    flipped = re.sub(r"\bcannot\b", "can", re.sub(r"\b(?:not|never) ", "", sent, count=1), count=1)
    assume(flipped != sent)
    assert support_problems(flipped, [CLAUSES[key]]), flipped


SWAPS = [("business", "calendar"), ("calendar", "business"), ("at least", "at most"), ("before", "after"),
         ("free of charge", "for a fee"), ("within", "after"), ("يوم عمل", "يوماً تقويمياً"), ("مجاناً", "برسوم")]


SWAPPABLE = [(k, s, old, new) for k, s in SENTENCES for old, new in SWAPS if old in s and new not in CLAUSES[k]]


@given(st.sampled_from(SWAPPABLE), polite)
@settings(max_examples=300)
def test_swapping_a_key_word_is_rejected(item, before):
    key, sent, old, new = item
    assert support_problems(before + sent.replace(old, new, 1), [CLAUSES[key]])


WITH_NUMBERS = [(k, s) for k, s in SENTENCES if re.search(r"\d", s)]


@given(st.sampled_from(WITH_NUMBERS), st.integers(1, 400))
@settings(max_examples=300)
def test_changing_a_number_is_rejected(item, bump):
    key, sent = item
    nums = re.findall(r"\d+", sent)
    changed = sent.replace(nums[0], str(int(nums[0]) + bump), 1)
    assume(str(int(nums[0]) + bump) not in CLAUSES[key])
    assert support_problems(changed, [CLAUSES[key]])


@given(st.sampled_from(SENTENCES), st.sampled_from(sorted(CLAUSES)))
@settings(max_examples=500)
def test_a_quote_from_a_clause_on_another_subject_is_rejected(item, cited):
    """A real sentence, but from a clause on another subject than the one cited."""
    key, sent = item
    content = [t for t in tokenize(sent) if not t.isdigit()]
    shared = set(content) & set(tokenize(CLAUSES[cited]))
    assume(key != cited and content and len(shared) / len(content) < 0.4)
    assert support_problems(sent, [CLAUSES[cited]])


@given(st.sampled_from(range(len(NEGATE))))
def test_a_model_letter_that_contradicts_the_template_falls_back(which):
    sheet = {"case": "CASE-ABC123", "merchant": "Desert Gadgets", "date": "1 October 2026",
             "final_response": "12 January 2027", "amount": "AED 120.00", "deadline": "29 January 2027"}
    d = Decision("handoff_out_of_scope", "other")
    from dispute_desk.agent.draft import template_letter
    template = template_letter(d, sheet, "en")
    pat, rep = NEGATE[which]
    flipped = re.sub(pat, rep, template, count=1)
    assume(flipped != template and "not not" not in flipped)  # "not not satisfied" is a double negative
    text, source, warnings = write_letter(d, sheet, "en", [], ScriptedModel([flipped]))
    assert source == "template" and text == template
