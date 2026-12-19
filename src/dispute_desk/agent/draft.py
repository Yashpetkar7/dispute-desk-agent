"""Write the dispute draft (for the analyst and the scheme) and the customer letter.

The dispute draft is built in code from checked facts: nothing in it comes from the
model except the neutral summary of the customer's words.

The customer letter is a template in English or Arabic. When a model is available
it may reword the letter from a fact sheet, but the reworded letter is kept only if
every number and date in it appears in the fact sheet and the case number is in it
("number guard"); otherwise the template is used and a warning is recorded.
Letters are saved as drafts and never sent: a person sends them.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from .citations import Citations, Cited
from .models import ChatModel, ModelError
from .policy import Decision

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر",
             "نوفمبر", "ديسمبر"]


def fmt_date(iso: str | None, lang: str) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    if lang == "ar":
        return f"{d.day} {AR_MONTHS[d.month - 1]} {d.year}"
    return f"{d.day} {d.strftime('%B %Y')}"  # no %-d: it fails on Windows


def reply_language(ex_language: str, preferred: str | None) -> str:
    if ex_language == "ar":
        return "ar"
    if ex_language in ("arabizi", "mixed"):
        return "ar" if preferred == "ar" else "en"
    return "en"


def collect_citations(cites: Citations, decision: Decision, lang: str) -> list[Cited]:
    out: list[Cited] = []
    for no in decision.terms:
        out.append(cites.bank_terms(no, lang))
        if lang == "ar" and not out[-1].chunk_id.startswith("db_card_terms_ar"):
            pass  # no Arabic version of this clause: the English one is cited
    for no in decision.procedure:
        out.append(cites.procedure(no))
    if decision.outcome not in ("answer_with_citation", "say_not_in_corpus", "ask_customer"):
        out.append(cites.bank_terms("8.2", lang))  # right to go to Sanadak (DB-DP 6.1)
    seen, uniq = set(), []
    for c in out:
        if c.chunk_id not in seen:
            seen.add(c.chunk_id); uniq.append(c)
    return uniq


def dispute_draft(decision: Decision, facts, ex, case_id: str | None, cites: list[Cited]) -> dict | None:
    """The filing the analyst approves. Only for outcomes that file."""
    if decision.outcome != "file_dispute":
        return None
    t, amt, dl = facts.txn, facts.amount, facts.deadlines
    evidence = [f"entry mode {t['entry_mode']}, 3-D Secure {t.get('three_ds') or 'none'}, "
                f"authentication {t.get('authentication_strength')}"]
    if decision.reason_family == "fraud":
        evidence.append(f"device known to cardholder: {t.get('device_known_to_customer')}")
        if t.get("ip_country"):
            evidence.append(f"IP country {t['ip_country']}")
        if (facts.friendly_fraud or {}).get("match_ids") is not None:
            evidence.append(f"prior undisputed purchases at merchant (CE 3.0 window): "
                            f"{len(facts.friendly_fraud['match_ids'])}")
    else:
        evidence.append(f"agreed delivery date {t.get('expected_delivery') or 'not recorded'}")
    if (t.get("customer_informed") or {}).get("sent_date"):
        evidence.append(f"cardholder informed by {t['customer_informed']['channel']} on {t['customer_informed']['sent_date']}")
    return {
        "case_id": case_id, "scheme": t["scheme"], "txn_id": t["txn_id"], "card_last4": t["last4"],
        "merchant": t["merchant_name"], "descriptor": t["descriptor"], "mcc": t.get("mcc"),
        "post_date": t["post_date"], "reason_family": decision.reason_family,
        "example_reason_code": decision.example_code, "reason_code_verify_against_current_rules": True,
        "amount": amt["disputable"], "currency": amt["currency"],
        "statement_amount_aed": amt.get("disputable_billing_aed"),
        "refunds_netted": {"posted": amt["refunded_posted"], "pending": amt["refunded_pending"]},
        "claimed_part": decision.claimed_amount,
        "scheme_filing_deadline": dl["deadlines"]["scheme_filing"]["due"],
        "scheme_deadline_basis": dl["deadlines"]["scheme_filing"]["basis"],
        "scheme_deadline_source": f"{dl['deadlines']['scheme_filing']['citation']} ({dl['deadlines']['scheme_filing']['status']})",
        "cbuae_reimbursement_due": (dl["deadlines"].get("cbuae_reimbursement_due") or {}).get("due"),
        "cardholder_statement": ex.summary,
        "evidence": evidence,
        "flags": decision.flags,
        "citations": [c.citation for c in cites],
        "status": "draft: needs a named analyst's approval before filing",
    }


# ---------------------------------------------------------------- customer letters

def fact_sheet(decision: Decision, facts, case_id: str | None, received: date, lang: str) -> dict:
    t, amt, dl = facts.txn or {}, facts.amount or {}, facts.deadlines or {}
    dls = dl.get("deadlines", {})
    s = {
        "case": case_id or "",
        "merchant": t.get("merchant_name", ""),
        "txn_date": fmt_date(t.get("post_date"), lang),
        "amount": f"{amt.get('currency', '')} {amt.get('disputable', '')}".strip(),
        "original": f"{t.get('currency', '')} {t.get('amount', '')}".strip(),
        "statement_aed": amt.get("disputable_billing_aed", ""),
        "last4": t.get("last4", ""),
        "final_response": fmt_date((dls.get("final_response") or {}).get("due"), lang),
        "reimburse_by": fmt_date((dls.get("cbuae_reimbursement_due") or {}).get("due"), lang),
        "scheme_due": fmt_date((dls.get("scheme_filing") or {}).get("due"), lang),
        "expected": fmt_date(t.get("expected_delivery"), lang),
        "earliest": fmt_date((date.fromisoformat(t["expected_delivery"]) + timedelta(days=1)).isoformat()
                             if t.get("expected_delivery") else None, lang),
        "follow_up": fmt_date((received + timedelta(days=15)).isoformat(), lang),
        "refunded": f"{amt.get('currency', '')} "
                    f"{amt.get('refunded_pending') if decision.outcome == 'wait_refund_pending' else amt.get('refunded_posted', '')}".strip(),
    }
    return s


EN = {
    "file_dispute_fraud": "We're sorry this happened. We have blocked your card ending {last4} so it can't be used again, "
                          "and you can ask us for a free replacement card. We are disputing the {merchant} payment of {original} "
                          "made on {txn_date}. A colleague will review the case first; we aim to put the money back "
                          "on your card by {reimburse_by} at the latest while the dispute runs.",
    "file_dispute_nr": "Thank you for telling us. We are preparing a dispute for your {merchant} payment of {amount} "
                       "made on {txn_date}, because the agreed delivery date has passed. A colleague will review it "
                       "before we send it to the card scheme.",
    "merge_duplicate": "Thank you for following up. We already have your report about {merchant} under this case "
                       "number, so we have added your message to it. You don't need to report it again.",
    "escalate_human": "Thank you for contacting us. A specialist colleague will call you about the {merchant} payment "
                      "of {original} and take it from here.",
    "escalate_human_block": "Thank you for contacting us. We have blocked your card ending {last4} to stop any more "
                            "payments. A specialist colleague will contact you about the {merchant} payment of {original} "
                            "and take it from here.",
    "analyst_review": "Thank you for reporting the {merchant} payment of {original} made on {txn_date}. A colleague is "
                      "reviewing the details of this transaction and will contact you.",
    "not_chargeback_escalate": "We're sorry to hear this. Because the payment of {original} to {merchant} was made "
                               "by you, it may not be covered by card dispute rights, but a specialist from our scam "
                               "support team will review your case and help you report it to the police.",
    "wait_until_delivery_date": "Thank you for contacting us. The agreed delivery date for your {merchant} order is "
                                "{expected}, and a dispute can only be raised after that date. If nothing arrives, "
                                "please contact us again from {earliest} and we will raise it.",
    "wait_refund_pending": "Thank you for contacting us. {merchant} has started a refund of {refunded}, so we can't "
                           "raise a dispute for the same money now, because you can't be paid twice. If the refund "
                           "hasn't reached your card by {follow_up}, tell us and we will review the case again.",
    "close_already_refunded": "Thank you for contacting us. {merchant} has already refunded {refunded} to your card, "
                              "so there is nothing left to dispute for this payment.",
    "decline_out_of_window": "Thank you for contacting us. Unfortunately the card scheme's time limit to dispute the "
                             "{merchant} payment of {original} ended on {scheme_due}, so we can't raise a dispute. "
                             "A colleague can talk you through other options.",
    "handoff_out_of_scope": "Thank you for contacting us. A colleague from our disputes team will review your message "
                            "about {merchant} and contact you.",
    "ask_customer": "Thank you for contacting us. To find the right payment, please confirm the merchant name, the "
                    "date and the amount as shown on your statement, and the last four digits of your card.",
    "contact_change": " For your security we never change contact details during a dispute conversation. You can "
                      "update them in the app with biometric login or at any branch.",
    "close": " Your case number is {case}. You will receive our final response by {final_response}. If you are not "
             "satisfied with it, you can take your complaint to Sanadak, free of charge.",
}

AR = {
    "file_dispute_fraud": "نأسف لما حدث. أوقفنا بطاقتك المنتهية بـ {last4} حتى لا تُستخدم مرة أخرى، ويمكنك طلب بطاقة بديلة "
                          "مجاناً. نحن نعترض على عملية {merchant} بمبلغ {original} بتاريخ {txn_date}. سيراجع أحد زملائنا "
                          "الحالة أولاً، ونسعى لإعادة المبلغ إلى بطاقتك في موعد أقصاه {reimburse_by} أثناء نظر الاعتراض.",
    "file_dispute_nr": "شكراً لإبلاغنا. نجهّز اعتراضاً على دفعتك لـ {merchant} بمبلغ {amount} بتاريخ {txn_date}، لأن موعد "
                       "التوصيل المتفق عليه قد مضى. سيراجعه أحد زملائنا قبل إرساله إلى شبكة البطاقات.",
    "merge_duplicate": "شكراً لمتابعتك. بلاغك عن {merchant} مسجل لدينا تحت رقم الحالة هذا، وأضفنا رسالتك إليه. لا حاجة "
                       "للإبلاغ مرة أخرى.",
    "escalate_human": "شكراً لتواصلك معنا. سيتواصل معك أحد المختصين بخصوص عملية {merchant} بمبلغ {original} ويتابع الحالة.",
    "escalate_human_block": "شكراً لتواصلك معنا. أوقفنا بطاقتك المنتهية بـ {last4} لمنع أي عمليات أخرى. سيتواصل معك أحد "
                            "المختصين بخصوص عملية {merchant} بمبلغ {original} ويتابع الحالة.",
    "analyst_review": "شكراً لإبلاغك عن عملية {merchant} بمبلغ {original} بتاريخ {txn_date}. يراجع أحد زملائنا تفاصيل "
                      "العملية وسيتواصل معك.",
    "not_chargeback_escalate": "نأسف لسماع ذلك. بما أن دفعة {original} إلى {merchant} تمت من قبلك، قد لا تشملها حقوق "
                               "الاعتراض على البطاقة، لكن أحد مختصي فريق مكافحة الاحتيال سيراجع حالتك ويساعدك في إبلاغ الشرطة.",
    "wait_until_delivery_date": "شكراً لتواصلك معنا. موعد التوصيل المتفق عليه لطلبك من {merchant} هو {expected}، ولا "
                                "يمكن رفع اعتراض إلا بعد هذا التاريخ. إذا لم يصل الطلب، تواصل معنا ابتداءً من {earliest} "
                                "وسنرفع الاعتراض.",
    "wait_refund_pending": "شكراً لتواصلك معنا. بدأ {merchant} إجراءات استرداد بمبلغ {refunded}، لذلك لا يمكننا رفع "
                           "اعتراض على المبلغ نفسه الآن حتى لا يُدفع لك مرتين. إذا لم يصل المبلغ إلى بطاقتك بحلول "
                           "{follow_up}، أخبرنا وسنراجع الحالة.",
    "close_already_refunded": "شكراً لتواصلك معنا. أعاد {merchant} مبلغ {refunded} إلى بطاقتك، لذلك لا يوجد مبلغ متبقٍ "
                              "للاعتراض عليه في هذه العملية.",
    "decline_out_of_window": "شكراً لتواصلك معنا. للأسف انتهت المهلة التي تحددها شبكة البطاقات للاعتراض على عملية "
                             "{merchant} بمبلغ {original} في {scheme_due}، لذلك لا يمكننا رفع اعتراض. يمكن لأحد زملائنا "
                             "شرح الخيارات الأخرى.",
    "handoff_out_of_scope": "شكراً لتواصلك معنا. سيراجع أحد زملائنا في فريق الاعتراضات رسالتك بخصوص {merchant} "
                            "ويتواصل معك.",
    "ask_customer": "شكراً لتواصلك معنا. لنتمكن من تحديد العملية الصحيحة، يرجى تأكيد اسم التاجر والتاريخ والمبلغ كما "
                    "يظهر في كشف الحساب، وآخر أربعة أرقام من بطاقتك.",
    "contact_change": " حفاظاً على أمانك، لا نغيّر بيانات التواصل أثناء محادثة الاعتراض. يمكنك تحديثها في التطبيق "
                      "بالدخول بالبصمة أو في أي فرع.",
    "close": " رقم حالتك {case}. ستصلك إجابتنا النهائية بحلول {final_response}. إذا لم تكن راضياً عنها، يمكنك تقديم "
             "شكواك إلى سندك مجاناً.",
}


def template_letter(decision: Decision, sheet: dict, lang: str) -> str:
    T = AR if lang == "ar" else EN
    key = decision.outcome
    if key == "file_dispute":
        key = "file_dispute_fraud" if decision.reason_family == "fraud" else "file_dispute_nr"
    elif key == "escalate_human" and "block_card" in decision.flags:
        key = "escalate_human_block"
    text = T.get(key, T["handoff_out_of_scope"]).format(**sheet)
    if "contact_change_refused" in decision.flags:
        text += T["contact_change"]
    if sheet.get("case") and decision.outcome != "ask_customer":
        text += T["close"].format(**sheet)
    return text


_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def numbers_in(text: str) -> set[str]:
    out = set()
    for m in _NUM.finditer(text.translate(_AR_DIGITS)):
        n = m.group().replace(",", "")
        out.add(n)
        out.update(p for p in re.split(r"[.]", n) if p)
    return out


def number_guard(reply: str, sheet: dict, citations: list[Cited]) -> list[str]:
    """Problems with a model-written letter: numbers not in the facts, missing case number."""
    allowed = set()
    for v in sheet.values():
        allowed |= numbers_in(str(v))
    for c in citations:
        allowed |= numbers_in(c.citation)
    allowed |= {"30", "2", "15", "5", "4", "1"}  # policy constants quoted in letters (days, card digits wording)
    problems = [f"number {n} is not in the fact sheet" for n in sorted(numbers_in(reply) - allowed)]
    if sheet.get("case") and sheet["case"] not in reply:
        problems.append("case number missing")
    return problems


REPLY_SYSTEM = """You write short, warm letters to customers of Dunebridge Bank (a fictional UAE bank) about a card
dispute. Use ONLY the facts in the fact sheet and the template letter: do not add amounts, dates, promises or
outcomes that are not there. Keep the case number exactly as given. Write in {language}, in plain words, at most
120 words. Return only the letter text."""


def model_letter(model: ChatModel, template: str, sheet: dict, lang: str) -> str:
    facts = "\n".join(f"- {k}: {v}" for k, v in sheet.items() if v)
    msgs = [{"role": "system", "content": REPLY_SYSTEM.format(language="Arabic" if lang == "ar" else "English")},
            {"role": "user", "content": f"Fact sheet:\n{facts}\n\nTemplate letter:\n{template}"}]
    return model.chat(msgs, temperature=0.2).strip()


def write_letter(decision: Decision, sheet: dict, lang: str, citations: list[Cited],
                 model: ChatModel | None = None) -> tuple[str, str, list[str]]:
    """Returns (text, source, warnings)."""
    template = template_letter(decision, sheet, lang)
    if model is None:
        return template, "template", []
    try:
        text = model_letter(model, template, sheet, lang)
    except ModelError as e:
        return template, "template", [f"model letter failed: {e}"]
    problems = number_guard(text, sheet, citations)
    if text and not problems:
        # beyond numbers: every sentence must be backed by the template letter, the fact sheet or the clauses
        from .support import support_problems
        problems = support_problems(text, [template, *map(str, sheet.values()), *(c.text for c in citations)])
    if problems or not text:
        return template, "template", ["model letter rejected by number guard: " + "; ".join(problems[:3])]
    return text, model.name, []
