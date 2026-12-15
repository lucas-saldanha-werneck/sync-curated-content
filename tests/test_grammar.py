import pytest
from lib.grammar import validate_text, validate_triggers, validate_type, GrammarError

PAGES = {"energia-e-recarga", "pessoal"}

test_bad = ["a <b>", "x <!-- curated:r1 -->", "![[img.png]]", "![a](b)", "```py"]
test_bad.append("---\nfront")
test_bad.extend(["veja curated:r9", "[l](javascript:alert(1))", "[l](obsidian://open)", "[[pagina-inexistente]]", "zero\u200bwidth", "https://outro.com/x"])

@pytest.mark.parametrize("bad", test_bad)
def test_rejects(bad):
    with pytest.raises(GrammarError):
        validate_text(bad, 600, PAGES, source_url="https://fonte.com/a")

def test_accepts_plain_markdown_and_links():
    s = validate_text("Tarifa de **R$ 1,20/kWh** ([[energia-e-recarga]]). Fonte: https://fonte.com/a\r\n- item", 600, PAGES, "https://fonte.com/a")
    assert "\r" not in s and s.endswith("- item")

def test_length():
    with pytest.raises(GrammarError): validate_text("x" * 601, 600, PAGES)

def test_triggers_and_type():
    assert validate_triggers(["Solar", "solar", "banana", "inversor"], {"solar", "inversor"}) == ["solar", "inversor"]
    with pytest.raises(GrammarError): validate_triggers(["banana"], {"solar"})
    assert validate_type("skill", ["skill", "plugin"]) == "skill"
    with pytest.raises(GrammarError): validate_type("virus", ["skill"])

def test_reference_link_rejected():
    with pytest.raises(GrammarError):
        validate_text("[click][1]\n[1]: javascript:alert(1)", 600, PAGES)

def test_curated_case_insensitive():
    with pytest.raises(GrammarError):
        validate_text("Curated:r9", 600, PAGES)

def test_bare_bad_scheme_rejected():
    with pytest.raises(GrammarError):
        validate_text("Check this: javascript:alert(1)", 600, PAGES)

def test_portuguese_data_word_allowed():
    s = validate_text("data: 2026-09-10 — publicado", 600, PAGES)
    assert "2026-09-10" in s

def test_data_uri_rejected():
    with pytest.raises(GrammarError):
        validate_text("data:text/html;base64,AAAA", 600, PAGES)
    with pytest.raises(GrammarError):
        validate_text("file:///etc/passwd", 600, PAGES)
    with pytest.raises(GrammarError):
        validate_text("obsidian://open", 600, PAGES)

def test_scheme_is_case_insensitive():
    # uppercase http(s) is still an http(s) URL: bare ones must match the source, other schemes stay rejected
    with pytest.raises(GrammarError):
        validate_text("see HTTPS://evil.example/x", 600, PAGES, source_url="https://ok.example/a")
    with pytest.raises(GrammarError):
        validate_text("see HTTP://evil.example/x", 600, PAGES, source_url="https://ok.example/a")
    with pytest.raises(GrammarError):
        validate_text("[a](HTTP://evil.example/x)", 600, PAGES, source_url="https://ok.example/a")
    with pytest.raises(GrammarError):
        validate_text("[a](JavaScript:alert(1))", 600, PAGES)
    with pytest.raises(GrammarError):
        validate_text("[a][1]\n[1]: FTP://x.example", 600, PAGES)
    assert "HTTPS://ok.example/a" in validate_text("[a](HTTPS://ok.example/a)", 600, PAGES, source_url="HTTPS://ok.example/a")
