"""Tokenising for English and Arabic (with light normalisation)."""

from __future__ import annotations

import re

_TASHKEEL = re.compile(r"[ً-ْٰـ]")
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:\.[0-9]+)*|[ء-ي0-9]+")
_AR_PREFIXES = ("وال", "بال", "فال", "كال", "لل", "ال")

STOP_EN = set("""a an and are as at be by can do does for from has have how i if in into is it its may me my
no not of on or our so than that the their them then there these they this to us was we were what when where
which while who will with you your yours""".split())
STOP_AR = set("""في من على الى إلى عن مع هذا هذه ذلك التي الذي او أو ثم قد لا ما هل كيف كم انا أنا هو هي
نحن انت أنت لي لك""".split())


def normalise_arabic(text: str) -> str:
    text = _TASHKEEL.sub("", text)
    return (text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
            .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))


def _stem_en(tok: str) -> str:
    for suf in ("ations", "ation", "ising", "izing", "ised", "ized", "ing", "ies", "ed", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)] + ("y" if suf == "ies" else "")
    return tok


def _stem_ar(tok: str) -> str:
    for p in _AR_PREFIXES:
        if tok.startswith(p) and len(tok) - len(p) >= 3:
            return tok[len(p):]
    return tok


def is_arabic(text: str) -> bool:
    letters = re.findall(r"[A-Za-zء-ي]", text)
    return bool(letters) and sum(1 for c in letters if "ء" <= c <= "ي") / len(letters) > 0.5


def tokenize(text: str) -> list[str]:
    text = normalise_arabic(text.lower())
    out = []
    for tok in _TOKEN.findall(text):
        if tok in STOP_EN or tok in STOP_AR:
            continue
        if tok[0].isascii():
            out.append(_stem_en(tok) if tok.isalpha() else tok)
        else:
            out.append(_stem_ar(tok))
    return out
