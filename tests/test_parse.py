"""Parser tests. The public-rule-book fixtures below are MADE-UP text shaped like the real
layouts (numbering, page furniture, Visa "ID#" markers). They are not quotes of any rule book."""

from dispute_desk.config import BANK_CORPUS_DIR
from dispute_desk.rag.parse import parse_source, split_clauses
from dispute_desk.rag.sources import ALL_SOURCES, Source


def test_bank_terms_parse_into_cited_clauses():
    src = ALL_SOURCES["db_card_terms"]
    clauses = parse_source(src, BANK_CORPUS_DIR / src.local_file)
    ids = {c.clause_id for c in clauses}
    assert {"DB-CT 7.2", "DB-CT 7.4", "DB-CT 9.1"} <= ids
    c72 = next(c for c in clauses if c.clause_id == "DB-CT 7.2")
    assert "30 business days" in c72.text
    assert c72.citation.startswith("DB Card Terms DB-CT 7.2")
    assert c72.chunk_id == "db_card_terms::DB-CT 7.2"


def test_arabic_terms_detected_as_arabic():
    src = ALL_SOURCES["db_card_terms_ar"]
    clauses = parse_source(src, BANK_CORPUS_DIR / src.local_file)
    assert clauses and all(c.language == "ar" for c in clauses)


CPS_LIKE = [  # made-up text, real-style numbering
    ("Consumer Protection Standards", 41), ("Article 5: Example Article", 41),
    ("5.1 Example Section", 41), ("5.1.1 Example Subsection", 41),
    ("5.1.1.46 Example clause one starts here and", 41), ("continues on the next line.", 41),
    ("41", 41), ("Consumer Protection Standards", 42),
    ("5.1.1.47 Example clause two.", 42), ("5.1.1.48 Example clause three.", 42), ("42", 42),
]


def test_cbuae_layout_profile():
    src = Source("t_cps", "Test CPS", "Test CPS", "pdf", "cbuae_cps", ("https://example.invalid/cps.pdf",))
    clauses = split_clauses(CPS_LIKE, src)
    assert [c.clause_id for c in clauses] == ["5.1.1.46", "5.1.1.47", "5.1.1.48"]
    assert clauses[0].text == "Example clause one starts here and continues on the next line."
    assert clauses[0].heading.startswith("Article 5 Example Article > 5.1 Example Section")
    assert clauses[0].citation == "Test CPS 5.1.1.46, p.41"
    assert clauses[1].url.endswith("#page=42")


VISA_LIKE = [  # made-up text, Visa-style headings and ID# markers
    ("Visa Core Rules and Visa Product and Service Rules", 900),
    ("10.1 Example Other Chapter", 900), ("Not kept.", 900), ("ID#: 0000001", 900),
    ("11.2 Example Dispute Section", 901), ("First made-up rule text.", 901), ("ID#: 0000002", 901),
    ("11.3 Another Example Section", 902), ("Second made-up rule text.", 902), ("ID#: 0000003", 902),
    ("11.4 Third Example Section", 903), ("Third made-up rule text.", 903), ("ID#: 0000004", 903),
]


def test_visa_profile_keeps_chapter_11_and_cites_id():
    src = Source("t_visa", "Test Visa", "Test Visa", "pdf", "visa_rules", ("https://example.invalid/v.pdf",),
                 keep_sections=("11",))
    clauses = split_clauses(VISA_LIKE, src)
    assert [c.clause_id for c in clauses] == ["11.2 ID#0000002", "11.3 ID#0000003", "11.4 ID#0000004"]
    assert clauses[0].text == "First made-up rule text."


def test_fallback_when_layout_unrecognised():
    src = Source("t_fb", "Test FB", "Test FB", "pdf", "cbuae_cps")
    lines = [("plain paragraph text with no numbering " * 10, p) for p in range(1, 6)]
    clauses = split_clauses(lines, src)
    assert clauses and all(c.parse_mode == "fallback" for c in clauses)
    assert clauses[0].clause_id == "chunk 1"
