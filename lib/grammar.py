"""Gramática restrita: o que vem do modelo só entra no vault se passar aqui."""
from __future__ import annotations
import re

class GrammarError(ValueError): ...

CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\u200b-\u200f\u2028\u2029\ufeff]")
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
MDLINK = re.compile(r"\]\(([^)\s]+)\)")
REFLINK = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.M)
BADSCHEME = re.compile(r"\b(javascript|vbscript):|\b(data|file|obsidian):(//|[a-z]+/|[^\s]*base64)", re.I)
URL = re.compile(r"https?://[^\s)\]]+", re.I)

def validate_text(s: str, max_len: int, allowed_pages: set[str], source_url: str | None = None) -> str:
    if s is None: raise GrammarError("texto nulo")
    s = s.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(s) > max_len: raise GrammarError(f"text with {len(s)} > {max_len}")
    if CTRL.search(s): raise GrammarError("control/invisible character")
    s_lower = s.lower()
    for bad in ("<", ">", "![[", "![", "```"):
        if bad in s: raise GrammarError(f"proibido: {bad!r}")
    if "curated:" in s_lower: raise GrammarError("proibido: 'curated:'")
    if s.startswith("---"): raise GrammarError("frontmatter no texto")
    if BADSCHEME.search(s): raise GrammarError("esquema de URI proibido")
    for m in MDLINK.finditer(s):
        if not m.group(1).lower().startswith("https://"): raise GrammarError(f"link with forbidden scheme: {m.group(1)[:40]}")
    for m in REFLINK.finditer(s):
        url = m.group(1)
        if not url.lower().startswith("https://"): raise GrammarError(f"reference link with forbidden scheme: {url[:40]}")
    for u in URL.findall(s):
        if source_url is None or u.rstrip(".,") != source_url: raise GrammarError(f"url fora da fonte: {u[:60]}")
    allowed = {p.lower() for p in allowed_pages}
    for m in WIKILINK.finditer(s):
        if m.group(1).strip().lower() not in allowed: raise GrammarError(f"wikilink fora da allowlist: {m.group(1)}")
    return s

def validate_triggers(triggers: list[str], vocab: set[str]) -> list[str]:
    out = []
    for t in triggers or []:
        k = (t or "").strip().lower()
        if k in vocab and k not in out: out.append(k)
    if not out: raise GrammarError("no trigger from the vocabulary")
    return out[:8]

def validate_type(t: str, types: list[str]) -> str:
    if t not in types: raise GrammarError(f"type outside the vocabulary: {t}")
    return t
