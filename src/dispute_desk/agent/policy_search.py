"""Search for customers' policy questions, over the customer-facing card terms only.

Why a separate search: customers ask in everyday words ("money back", "not happy", "freeze my card", "ما وصلت"),
while the terms use formal ones ("reimburse", "not satisfied", "block", "لم تصل"). Plain BM25 over every bank
document then ranks a neighbouring clause first, or an internal staff procedure. This search:

1. looks only at the card terms a customer is meant to read (English and Arabic), not the staff procedure;
2. indexes each clause with its own heading (counted twice) and its text, without the parent section heading
   that every clause in a section shares;
3. repairs spelling against the terms' own words and adds the terms' wording for common customer phrasings,
   from a small bank-domain thesaurus that is written per topic, not per test question;
4. reports, for each hit, how many of the question's topics it covers, so the judge can say "not covered"
   when the best clause only shares generic words like "card" or "limit".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..rag.index import BM25
from ..rag.text import normalise_arabic, tokenize

CUSTOMER_SOURCES = ("db_card_terms", "db_card_terms_ar")

# Words that appear in nearly any card question; they help ranking but don't show a clause answers it.
GENERIC = set(tokenize("""card cards bank account money payment payments transaction transactions purchase
purchases charge charges pay paid customer dunebridge debit credit get got back need help still use used tell please
time"""))
GENERIC_AR = set(tokenize("بطاقه بطاقتي عمليه معامله مبلغ فلوس بنك اعتراض حساب"))
# Filler words in questions that carry no topic.
FILLER = set(tokenize("""about being look looked looking put would could should want know set up also really
anything something someone thing things way able going happen happens happened okay ok mean""")) | set(
    tokenize("اقدر اقدر شو وش اسوي ابي ابغي ابغى لازم ممكن ليش يعني بس علي عن تاخذون ارفع اذا لو"))

# Customer phrasing -> wording used in the terms. Patterns are matched on the lower-cased question.
THESAURUS_EN: list[tuple[str, str]] = [
    # getting money back
    (r"\b(?:refund\w*|money back|pay(?:ing)? (?:me )?back|paid back|get (?:it|my money|the money) back|"
     r"reimburs\w*|compensat\w*|return my money|cover (?:me|the loss)|be covered|am i (?:still )?covered|"
     r"protected)\b", "!reimburse"),
    # time limits
    (r"\b(?:how long|deadline|time limit|how many days|how much time|too late|cut-?off|within how)\b",
     "days time limit"),
    (r"\b(?:how (?:quickly|soon|fast)|when will|when do|how long until|by when)\b", "within days"),
    # reporting
    (r"\b(?:report\w*|tell you|let you know|flag|notify|inform you|raise it)\b", "report"),
    (r"\b(?:where|which (?:channel|way)s?|channels?|in the app|branch|by email|by phone|call you)\b",
     "app chat email phone branch channel"),
    (r"\b(?:both|same charge|same payment|twice|again)\b.*\b(?:report|email|app)\b|"
     r"\b(?:report|email|app)\b.*\b(?:both|twice|again|as well)\b", "one channel enough link same case"),
    # not authorised
    (r"\b(?:fraud\w*|stolen|hack\w*|without (?:my )?(?:permission|consent|knowledge)|didn'?t (?:make|authori[sz]e|do)|"
     r"never made|not mine|don'?t recogni[sz]e|unknown|strange|suspicious|someone (?:else )?used|"
     r"i didn'?t authori[sz]e|unauthori[sz]ed)\b", "unauthorised recognise fraud"),
    # blocking and replacing the card
    (r"\b(?:freez\w*|block\w*|lock\w*|stop (?:my|the) card|cancel (?:my|the) card)\b", "block card"),
    (r"\b(?:new card|replacement|replace (?:my|the) card)\b", "replacement card issued free"),
    # security codes and negligence
    (r"\b(?:otp|one[- ]time (?:password|code)|pin|cvv|cvc|security code|sms code|verification code|"
     r"the code|passcode)\b", "otp pin security code"),
    (r"\b(?:shar\w*|gave|told (?:him|her|them|someone|a caller)|accidental\w*|by mistake|careless\w*|"
     r"negligen\w*|pretending|claim\w* to be|said (?:he|she|they) (?:was|were|work))\b", "sharing gross negligence"),
    (r"\bwho decides\b", "decides staff"),
    # provisional credit
    (r"\b(?:temporary|provisional|meanwhile|in the meantime|while (?:the|my) (?:dispute|case)|"
     r"until the case|put the money back)\b", "provisional credit dispute open"),
    # merchant refunds
    (r"\b(?:shop|store|seller|vendor|merchant)\b.*\brefund\w*|\brefund\w*.*\b(?:shop|store|seller|vendor|merchant)\b|"
     r"\brefund (?:is )?(?:on the way|pending|coming)\b", "merchant refund pending issued"),
    # goods not received
    (r"\b(?:parcel|package|delivery|deliver\w*|never (?:came|arrived)|didn'?t (?:arrive|come|get)|"
     r"not (?:received|arrived)|never got|order\w*|shipping)\b", "goods services arrive delivery date merchant"),
    # scams where the customer paid
    (r"\b(?:scam\w*|fake|investment|romance|job offer|sent money|paid (?:a|him|her|them|someone|a man)|"
     r"transferred|chargeback)\b", "scam authorised payment made yourself"),
    # currency
    (r"\b(?:exchange rate|conversion|convert\w*|currenc\w*|dollars?|euros?|usd|abroad|foreign|"
     r"overseas|in aed)\b", "foreign currency rate convert exchange fee"),
    # card schemes
    (r"\b(?:visa|mastercard|card schemes?|scheme)\b", "visa mastercard schemes time limits"),
    # complaints
    (r"\b(?:complain\w*|compliant)\b", "complaint"),
    (r"\b(?:reply|answer|respond\w*|response|hear back|get back to me|acknowledg\w*)\b",
     "acknowledge final response"),
    (r"\b(?:not happy|unhappy|disagree|dissatisfied|not satisfied|reject\w*|don'?t accept)\b",
     "satisfied final response"),
    (r"\b(?:outside the bank|ombudsman|independent|external|someone else|higher authority|escalat\w*|"
     r"go to someone|sanadak|complain to|who can i complain|where (?:can|do) i complain)\b",
     "sanadak independent ombudsman"),
    # contact details
    (r"\b(?:phone number|mobile number|email address|my email|the email|address|contact details)\b",
     "phone number email address contact details"),
    (r"\b(?:change|update|edit|replace)\b", "change"),
    # definitions
    (r"\b(?:business day|working day)s?\b", "business day monday friday"),
    (r"\b(?:what (?:counts as|is an?|does .{1,40} mean)|meaning of|definition of|what do you mean by)\b",
     "!definition"),
]

# Gulf and colloquial Arabic -> the terms' wording. Matched on normalised text.
THESAURUS_AR: list[tuple[str, str]] = [
    ("ابلغ|بلغت|ابلغكم|بلاغ|البلاغ", "الإبلاغ"),
    ("ما سويت|ما اعرف|ما عرف|بدون اذن|بدون علمي|احتيال|مسروق|انسرق|مو انا", "غير مصرح بها احتيالية"),
    ("ترجعون|رجعون|يرجع|ترجع|فلوسي|فلوس|تعوض|تعويض|استرجاع|استرداد|ترد لي", "نعيد مبلغ استرداد"),
    ("كم يوم|كم المده|المده|فات الوقت|الوقت|متي اخر|مهله", "مده يوم"),
    ("وين|التطبيق|الفرع|فرع|ايميل|اتصل", "التطبيق فرع البريد الهاتف قناه"),
    ("توقفون|وقف|تقفلون|قفل|تجمدون|تجميد|ايقاف", "نوقف البطاقه"),
    ("بطاقه جديده|بديله", "بطاقه بديله مجانا"),
    ("رمز|الرقم السري|كلمه السر|otp|او تي بي", "رمز التحقق الرقم السري"),
    ("عطيت|اعطيت|شاركت|قلت ل|بالغلط|اهمال", "مشاركه اهمال جسيم"),
    ("التاجر رجع|رجع لي المبلغ|المحل رجع|استرد", "التاجر اعاد المبلغ الاسترداد"),
    ("ما وصل|ماوصل|ما وصلت|ما وصلني|التوصيل|الطلب|طلبت|اغراض|الشحنه", "سلع خدمات لم تصل التسليم"),
    ("شكوي|شكواي|اشتكي|اشتكيت", "شكوي شكواك"),
    ("للرد|الرد|ردكم|يردون|تردون", "رد"),
    ("ما رضيت|مو راضي|ما عجبني|مب راضي|غير راضي|رفضتو|رفضتوا", "راضيا ردنا النهائي"),
    ("جهه مستقله|برا البنك|خارج البنك|جهه ثانيه|سندك|لمين|وين .{0,12}اشتكي|وين .{0,12}ارفع شكو", "سندك المستقله"),
]

_WORD = re.compile(r"[A-Za-z]{5,}")


@dataclass
class PolicyHit:
    chunk_id: str
    clause_id: str
    language: str
    heading: str
    text: str
    score: float
    coverage: float      # share of the question's topics this clause covers
    concept: bool        # covers at least one topic recognised from the thesaurus, not just a plain word
    weighted: float      # keyword score times coverage: rare words count, but only for a clause on topic

    def to_dict(self) -> dict:
        return {"chunk_id": self.chunk_id, "citation": self.clause_id, "language": self.language,
                "heading": self.heading, "text": self.text, "score": round(self.score, 3),
                "coverage": round(self.coverage, 2), "concept": self.concept,
                "weighted": round(self.weighted, 3)}


def _one_edit(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


class PolicySearch:
    def __init__(self, clauses: list):
        self.clauses = [c for c in clauses if c.source_id in CUSTOMER_SOURCES]
        self.tokens = []
        words: set[str] = set()
        for c in self.clauses:
            parts = [x.strip() for x in (c.heading or "").split(">")]
            own, parent = parts[-1], " ".join(parts[:-1])
            parent = re.sub(r"^DB-CT(?:-AR)? \d+\s*", "", parent)
            self.tokens.append(tokenize(f"{own} {own} {parent} {c.text}"))
            words |= {w.lower() for w in _WORD.findall(f"{own} {c.text}")}
        for pat, exp in THESAURUS_EN:
            words |= {w.lower() for w in _WORD.findall(exp + " " + re.sub(r"\\\w|\\b|[^A-Za-z]", " ", pat))}
        self.words = words
        self.bm25 = BM25(self.tokens)

    def repair(self, text: str) -> str:
        """Fix one-edit typos ("refnud", "reoprt") against the terms' own words."""
        def fix(m: re.Match) -> str:
            w = m.group(0)
            lw = w.lower()
            if lw in self.words or "'" in w:
                return w
            if len(lw) == 5:  # short words have many neighbours: fix swapped letters only
                near = [x for x in self.words if len(x) == 5 and sorted(x) == sorted(lw) and _one_edit(lw, x)]
            else:
                same = [x for x in self.words if len(x) == len(lw) and _one_edit(lw, x)]
                near = same or [x for x in self.words if _one_edit(lw, x)]
            return near[0] if len(near) == 1 else w
        return _WORD.sub(fix, text)

    def topics(self, question: str, language: str) -> list[tuple[set[str], bool]]:
        """The question's topics: one per matched phrase (its words plus the terms' wording), and one per
        remaining non-generic word."""
        if language == "ar":
            low = normalise_arabic(question.lower())
            table = [(re.compile(p), exp) for p, exp in THESAURUS_AR]
        else:
            low = self.repair(question).lower()
            table = [(re.compile(p), exp) for p, exp in THESAURUS_EN]
        groups, used = [], low
        generic = GENERIC_AR if language == "ar" else GENERIC
        for rx, exp in table:
            found = [m.group(0) for m in rx.finditer(low)]
            if found:
                g = set(tokenize(exp.lstrip("!"))) if exp.startswith("!") else set(tokenize(" ".join(found) + " " + exp))
                groups.append((g - generic - FILLER or g, True))
                used = rx.sub(" ", used)
        for t in tokenize(used):
            if t not in generic and t not in FILLER and len(t) >= 3 and not t.isdigit():
                groups.append(({t}, False))
        return [(g, c) for g, c in groups if g]

    def search(self, question: str, language: str = "en", k: int = 5) -> dict:
        topics = self.topics(question, language)
        generic = GENERIC_AR if language == "ar" else GENERIC
        query = [t for g, _ in topics for t in g] + [t for t in tokenize(question) if t in generic]
        scores = self.bm25.scores(query)
        allowed = [i for i, c in enumerate(self.clauses) if c.language == language]
        order = sorted((i for i in allowed if scores[i] > 0), key=lambda i: -scores[i])[:k]
        hits = []
        for i in order:
            toks = set(self.tokens[i])
            covered = [concept for g, concept in topics if g & toks]
            cov = len(covered) / len(topics) if topics else 0.0
            wcov = scores[i] * cov  # keyword score, scaled by how much of the question the clause covers
            c = self.clauses[i]
            hits.append(PolicyHit(c.chunk_id, c.clause_id, c.language,
                                  c.heading.split(">")[-1].strip() if c.heading else "", c.text, scores[i], cov,
                                  any(covered), wcov))
        low = not hits or max(h.coverage for h in hits[:3]) < 0.5
        return {"query": question, "mode": "policy-bm25", "low_confidence": low,
                "topics": [sorted(g) + (["*"] if concept else []) for g, concept in topics], "hits": [h.to_dict() for h in hits]}
