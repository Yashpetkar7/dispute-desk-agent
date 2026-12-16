"""Every time limit the code uses, with where it comes from.

`status` says how far the figure has been checked:
  primary    - read in the regulator's or scheme's own document
  secondary  - taken from a reputable summary (e.g. an acquirer's docs); confirm in the rule book
  to_verify  - believed correct but not yet checked in any source
  bank       - Dunebridge Bank's own (fictional) policy
Run `dispute-desk rules` to print this table.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    rule_id: str
    summary: str
    days: int
    day_kind: str  # "calendar" | "business"
    counted_from: str
    citation: str
    status: str
    source_url: str = ""


RULES: dict[str, Rule] = {r.rule_id: r for r in [
    Rule("SCHEME_FILING_120",
         "Issuer must raise a fraud or processing-error dispute within 120 days.",
         120, "calendar", "transaction processing (posting) date",
         "Visa Core Rules ch. 11 / Mastercard Chargeback Guide (per Adyen summary)",
         "secondary", "https://docs.adyen.com/risk-management/understanding-disputes/dispute-timeframes"),
    Rule("SCHEME_NON_RECEIPT_120",
         "Goods or services not received: 120 days from the expected delivery date.",
         120, "calendar", "last expected delivery or service date",
         "Visa Core Rules, Dispute Condition 13.1 / Mastercard 4853 (per Adyen summary)",
         "secondary", "https://docs.adyen.com/risk-management/understanding-disputes/dispute-timeframes"),
    Rule("SCHEME_NON_RECEIPT_CAP_540",
         "Non-receipt disputes can never be raised more than 540 days after processing.",
         540, "calendar", "transaction processing date",
         "Visa dispute rule clarifications",
         "secondary", "https://usa.visa.com/dam/VCOM/global/support-legal/documents/updates-and-clarifications-to-dispute-rule-language.pdf"),
    Rule("SCHEME_NON_RECEIPT_WAIT_15",
         "If no delivery date was agreed, wait 15 days after the transaction before disputing non-receipt.",
         15, "calendar", "transaction processing date",
         "Visa Dispute Condition 13.1 (not yet checked)", "to_verify"),
    Rule("CBUAE_REPORT_30BD",
         "Consumer has at least 30 business days to report an unauthorised transaction.",
         30, "business", "date the consumer was properly informed of the transaction",
         "CBUAE Consumer Protection Standards 5.1.1.46", "primary",
         "https://centralbank.ae/media/5crd24gm/cp-standards-pdf.pdf"),
    Rule("CBUAE_REIMBURSE_30CD",
         "Unauthorised payments reimbursed after investigation or within 30 calendar days of the report, whichever is first; not where the consumer acted fraudulently or with gross negligence.",
         30, "calendar", "day the matter was first reported",
         "CBUAE Consumer Protection Standards 5.1.1.47", "primary",
         "https://centralbank.ae/media/5crd24gm/cp-standards-pdf.pdf"),
    Rule("CBUAE_ACK_2BD",
         "Acknowledge a complaint in writing within 2 complete business days.",
         2, "business", "receipt of the complaint",
         "CBUAE Consumer Protection Regulation, Article 8 (8.1.2.5)", "primary",
         "https://rulebook.centralbank.ae/en/rulebook/article-8-complaint-management-and-complaint-resolution"),
    Rule("CBUAE_FINAL_30BD",
         "Give a written final response within 30 complete business days.",
         30, "business", "receipt of the complaint",
         "CBUAE Consumer Protection Regulation, Article 8 (8.1.3, paragraph number to confirm)", "primary",
         "https://rulebook.centralbank.ae/en/rulebook/article-8-complaint-management-and-complaint-resolution"),
    Rule("SANADAK_WAIT_30CD",
         "Consumer can take an unresolved complaint to Sanadak after waiting 30 calendar days (Sanadak's quiz says 15).",
         30, "calendar", "complaint to the bank",
         "Sanadak FAQ", "secondary", "https://sanadak.gov.ae/en/faqs/"),
    Rule("VISA_CE3_WINDOW",
         "Visa Compelling Evidence 3.0 looks at prior undisputed purchases 120 to 365 days before the disputed one.",
         365, "calendar", "disputed transaction date",
         "Visa CE 3.0 (per Stripe docs)", "secondary", "https://docs.stripe.com/disputes/api/visa-ce3"),
    Rule("DB_URGENT_10CD",
         "A case with 10 or fewer calendar days left on the scheme clock jumps the queue and goes to an analyst.",
         10, "calendar", "today",
         "Dunebridge Bank Dispute Procedure DB-DP 4.3", "bank"),
]}


def rule(rule_id: str) -> Rule:
    return RULES[rule_id]
