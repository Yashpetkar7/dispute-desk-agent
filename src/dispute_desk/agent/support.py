"""Does the cited text actually support what a model wrote? A code check, no model.

Numbers alone are not enough: "you have 30 calendar days" and "you have 30 business days" share every number,
and so do "we will block your card" and "we will not block your card". This module checks each sentence of a
model-written answer (or letter) against the text it rests on:

1. **Coverage.** Most of the sentence's content words must appear in the source, allowing for the customer
   phrasings in the policy thesaurus ("money back" for "reimburse").
2. **Key words.** Words that change a rule's meaning (business/calendar, before/after, within, at least, free,
   never, only, ...) must appear in the source too.
3. **Negation.** The sentence may not deny what the source states, or state what the source denies.
4. **Numbers.** Every number must appear in the source.

Sentences that only greet or point to a colleague are skipped. A failure is never shown to the customer: the
caller falls back to quoting the clause word for word, or to the template letter.

This is a strict keyword check, not an understanding of meaning. It errs towards rejecting a good paraphrase
(the safe side: the customer then gets the clause itself) rather than passing a wrong one.
"""

from __future__ import annotations

import re

from ..rag.text import normalise_arabic, tokenize
from .draft import numbers_in
from .policy_search import GENERIC, GENERIC_AR, THESAURUS_AR, THESAURUS_EN

MIN_SENTENCE_SUPPORT = 0.6
NEGATION_WINDOW = 4  # content words after a negation that it governs

_SENTENCE = re.compile(r"(?<=[.!?؟؛])\s+|\n+")
_CLAUSE_REF = re.compile(r"\(?\b(?:DB-CT(?:-AR)?|DB-DP|CBUAE|clause|البند)\s*[\d.]+\)?", re.I)

# words for greetings, pointing at the terms or at a colleague: a sentence made only of these says nothing
META = set(tokenize("""thank thanks dear hope helps help regards kind colleague colleagues reply contact question
questions ask asked glad happy assist please customer here terms term card cards say says said according our
bank dunebridge team soon touch further information let know answer answered published cover covered covers
note sincerely best wishes hello hi more any other else anything feel free""")) | set(tokenize(
    """شكرا شكراً عزيزي عزيزتي نأمل يسعدنا زميل زملائنا زملاؤنا سيرد يرد تواصل لتواصلك تواصلك سؤال سؤالك
    لسؤالك استفسارك لاستفسارك شروط الشروط
    بطاقه البطاقه بحسب وفقا وفقاً بنك البنك دونبريدج فريق قريبا قريباً المنشوره تغطي يغطي مع التحيه تحياتي"""))

# words that change what a rule means; each must be in the source if the answer uses it
KEY_WORDS = set(tokenize("""business calendar working before after within least most maximum minimum only
always never immediately straight free charge fee fees provisional provisionally reverse reversed permanent
automatically"""))
# Arabic key words by stem, because the adjective endings vary (تقويمية / تقويمياً / تقويمي)
KEY_STEMS_AR = tuple(normalise_arabic(x) for x in
                     ("تقويمي", "قبل", "بعد", "خلال", "الاقل", "اقل", "الاكثر", "اكثر", "فقط", "دائم", "ابدا",
                      "فور", "مجان", "رسوم", "مؤقت", "عمل"))


def _key_words(tokens: list[str]) -> set[str]:
    """Key words in a token list: English ones as they are, Arabic ones by stem."""
    out = {t for t in tokens if t in KEY_WORDS}
    for t in tokens:
        forms = [t] + ([t[1:]] if len(t) > 3 and t[0] in "بلوفك" else [])  # برسوم = ب + رسوم
        for stem in KEY_STEMS_AR:
            if any(f.startswith(stem) and len(f) <= len(stem) + 3 for f in forms):
                out.add(stem)
    return out

NEG_EN = {"not", "no", "never", "cannot", "can't", "won't", "don't", "doesn't", "isn't", "aren't", "wasn't",
          "didn't", "shouldn't", "mustn't", "without", "neither", "nor", "none"}
NEG_AR = {"لا", "لن", "ليس", "ليست", "لم", "غير", "بدون", "دون", "لسنا"}
_RAW_WORD = re.compile(r"[A-Za-z']+|[ء-ي]+|\d+|,")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(_CLAUSE_REF.sub(" ", text)) if s and s.strip()]


def _content(tokens: list[str], language_generic: set[str]) -> list[str]:
    return [t for t in tokens if t not in META and t not in language_generic and not t.isdigit() and len(t) > 1]


def _thesaurus_support(sentence: str, source_tokens: set[str]) -> set[str]:
    """Tokens of the sentence that are customer phrasings of words the source uses."""
    out: set[str] = set()
    low_en, low_ar = sentence.lower(), normalise_arabic(sentence.lower())
    for table, low in ((THESAURUS_EN, low_en), (THESAURUS_AR, low_ar)):
        for pat, exp in table:
            found = [m.group(0) for m in re.finditer(pat, low)]
            if found and set(tokenize(exp.lstrip("!"))) & source_tokens:
                for f in found:
                    out |= set(tokenize(f))
    return out


def _has_negation(sentence: str) -> bool:
    neg_ar = {normalise_arabic(x) for x in NEG_AR}
    return any(w in NEG_EN or w.endswith("n't") or normalise_arabic(w) in neg_ar
               for w in _RAW_WORD.findall(sentence.lower()))


def _best_source_sentence(content: list[str], source_sents: list[tuple[str, set[str]]]) -> tuple[str, float]:
    best, share = "", 0.0
    for sent, toks in source_sents:
        s = len(set(content) & toks) / len(content)
        if s > share:
            best, share = sent, s
    return best, share


def _negations(text: str) -> tuple[set[str], set[str]]:
    """(content tokens governed by a negation, content tokens stated without one)."""
    neg, pos = set(), set()
    for sent in _sentences(text):
        words = _RAW_WORD.findall(sent.lower().replace(",", " , ").replace("،", " , "))
        window = 0
        for w in words:
            if w == ",":  # a negation doesn't reach past a comma
                window = 0
                continue
            if w in NEG_EN or normalise_arabic(w) in {normalise_arabic(x) for x in NEG_AR} or w.endswith("n't"):
                window = NEGATION_WINDOW
                continue
            toks = tokenize(w)
            if not toks:
                continue
            (neg if window else pos).update(toks)
            window = max(0, window - 1)
    return neg, pos


def support_problems(answer: str, sources: list[str]) -> list[str]:
    """Reasons the sources don't support the answer; an empty list means every sentence is supported."""
    if not answer or not answer.strip():
        return []
    if not sources:
        return ["no source text to support the answer"]
    source_text = "\n".join(sources)
    src_tokens = set(tokenize(source_text))
    src_neg, src_pos = _negations(source_text)
    problems: list[str] = []
    extra_nums = numbers_in(answer) - numbers_in(source_text)
    if extra_nums:
        problems.append(f"numbers not in the source: {', '.join(sorted(extra_nums))}")
    source_sents = [(x, set(tokenize(x))) for x in _sentences(source_text)]
    ans_neg, ans_pos = _negations(answer)
    for t in sorted(ans_neg & src_pos - src_neg):
        problems.append(f"denies '{t}', which the source states")
    for t in sorted(ans_pos & src_neg - src_pos):
        problems.append(f"states '{t}', which the source only denies")
    for sent in _sentences(answer):
        toks = tokenize(sent)
        generic = GENERIC_AR if re.search(r"[ء-ي]", sent) else GENERIC
        content = _content(toks, generic)
        if not content:
            continue  # greeting or pointer to a colleague
        backed = (set(content) & src_tokens) | (_thesaurus_support(sent, src_tokens) & set(content))
        share = len(backed) / len(content)
        if share < MIN_SENTENCE_SUPPORT:
            missing = [t for t in content if t not in backed][:5]
            problems.append(f"sentence not supported ({share:.0%}): {sent[:80]!r}; missing {missing}")
        # the sentence it restates must agree with it on yes or no ("you can" against "you cannot")
        twin, overlap = _best_source_sentence(content, source_sents)
        if overlap >= 0.5 and _has_negation(sent) != _has_negation(twin):
            problems.append(f"{'denies' if _has_negation(sent) else 'drops the not in'} what the source says: "
                            f"{sent[:80]!r}")
        for k in sorted(_key_words(toks) - _key_words(list(src_tokens))):
            problems.append(f"key word '{k}' is not in the source: {sent[:80]!r}")
    return problems


def supported(answer: str, sources: list[str]) -> bool:
    return not support_problems(answer, sources)
