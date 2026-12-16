"""Where each rule book comes from and how to split it into clauses.

The public rule books are copyrighted. `dispute-desk fetch` downloads them to
data/raw/ for your own study; they are not committed to the repo. The bank's
own (fictional) policy lives in data/corpus/bank/ and is committed.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    short: str            # used in citations, e.g. "CBUAE CPS 5.1.1.46"
    kind: str             # pdf | html | markdown
    profile: str          # parser profile in parse.PROFILES
    urls: tuple[str, ...] = ()
    language: str = "en"
    keep_sections: tuple[str, ...] = ()   # keep only clauses whose heading path starts with one of these
    note: str = ""
    verified_parser: bool = False         # True once the profile has been run on the real file
    local_file: str = ""                  # for committed sources: file name in data/corpus/bank/


PUBLIC_SOURCES: list[Source] = [
    Source("cbuae_cps", "CBUAE Consumer Protection Standards", "CBUAE CPS", "pdf", "cbuae_cps",
           ("https://centralbank.ae/media/5crd24gm/cp-standards-pdf.pdf",),
           note="Clauses 5.1.1.43-5.1.1.48 cover unauthorised transactions."),
    Source("cbuae_art8", "CBUAE Consumer Protection Regulation, Article 8 (complaints)", "CBUAE Art. 8",
           "html", "cbuae_rulebook",
           ("https://rulebook.centralbank.ae/en/rulebook/article-8-complaint-management-and-complaint-resolution",)),
    Source("sanadak_faq", "Sanadak FAQs", "Sanadak FAQ", "html", "faq_html",
           ("https://sanadak.gov.ae/en/faqs/",)),
    Source("visa_core_rules", "Visa Core Rules and Visa Product and Service Rules", "Visa Rules", "pdf",
           "visa_rules",
           ("https://usa.visa.com/dam/VCOM/download/about-visa/visa-rules-public.pdf",),
           keep_sections=("11",),
           note="Very long (about 900 pages). Only chapter 11, Dispute Resolution, is kept by default; "
                "check the chapter number in your edition and change keep_sections if needed."),
    Source("visa_merchant_disputes", "Visa Merchant Dispute Management Guidelines", "Visa Merchant Guide",
           "pdf", "headings_pdf",
           ("https://bd.visa.com/dam/VCOM/global/support-legal/documents/merchants-dispute-management-guidelines.pdf",
            "https://usa.visa.com/dam/VCOM/global/support-legal/documents/merchants-dispute-management-guidelines.pdf")),
    Source("mastercard_cbg", "Mastercard Chargeback Guide", "Mastercard CBG", "pdf", "mastercard_cbg",
           ("https://www.mastercard.de/content/dam/mccom/global/documents/chargeback-guide.pdf",
            "https://www.mastercard.us/content/dam/public/mastercardcom/na/global-site/documents/chargeback-guide.pdf")),
]

BANK_SOURCES: list[Source] = [
    Source("db_card_terms", "Dunebridge Bank Card Terms (fictional)", "DB Card Terms", "markdown", "markdown",
           verified_parser=True, local_file="cardholder_terms.md"),
    Source("db_dispute_procedure", "Dunebridge Bank Dispute Procedure (fictional)", "DB Procedure", "markdown",
           "markdown", verified_parser=True, local_file="dispute_procedure.md"),
    Source("db_card_terms_ar", "شروط بطاقات بنك دونبريدج (fictional)", "DB Card Terms AR", "markdown", "markdown",
           language="ar", verified_parser=True, local_file="cardholder_terms_ar.md"),
]

ALL_SOURCES: dict[str, Source] = {s.source_id: s for s in PUBLIC_SOURCES + BANK_SOURCES}
