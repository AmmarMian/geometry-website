#!/usr/bin/env python3
"""Convert publications.bib into data/publications.json for Hugo.

Usage: scripts/build-publications.py [input.bib [output.json]]
Standard library only. Exits with an error (failing the deploy) on a broken
entry, so that a typo never silently drops a paper from the site.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
ACCENTS = {
    "'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
    "=": "\u0304", ".": "\u0307", "c": "\u0327", "v": "\u030c", "u": "\u0306",
    "H": "\u030b", "k": "\u0328", "r": "\u030a",
}
SYMBOLS = {
    "ss": "ß", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "aa": "å", "AA": "Å", "l": "ł", "L": "Ł", "i": "i", "j": "j",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ", "sigma": "σ", "phi": "φ",
    "Gamma": "Γ", "Delta": "Δ", "Lambda": "Λ", "Sigma": "Σ", "Phi": "Φ",
    "ell": "ℓ", "infty": "∞", "times": "×", "textendash": "–", "textemdash": "—",
}


class BibError(Exception):
    pass


class Parser:
    def __init__(self, text):
        self.s = text
        self.i = 0
        self.macros = {m: m for m in MONTHS}

    def fail(self, msg, pos=None):
        line = self.s.count("\n", 0, self.i if pos is None else pos) + 1
        raise BibError(f"line {line}: {msg}")

    def space(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek(self):
        self.space()
        return self.s[self.i] if self.i < len(self.s) else ""

    def expect(self, chars, where):
        c = self.peek()
        if not c or c not in chars:
            self.fail(f"expected {' or '.join(chars)} {where}, found {c or 'end of file'!r}")
        self.i += 1
        return c

    def word(self, what):
        self.space()
        m = re.compile(r'[^\s{}(),="#%]+').match(self.s, self.i)
        if not m:
            self.fail(f"expected {what}")
        self.i = m.end()
        return m.group()

    def delimited(self):
        """Read a {...} or "..." value, honouring nested braces and escapes."""
        start = self.i
        quoted = self.s[start] == '"'
        depth = 0 if quoted else 1
        self.i += 1
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "\\":
                self.i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            if depth < 0:
                self.fail("unbalanced '}'")
            if depth == 0 and c == ('"' if quoted else "}"):
                self.i += 1
                return self.s[start + 1:self.i - 1]
            self.i += 1
        self.fail("value is never closed (missing brace or quote)", start)

    def value(self):
        parts = []
        while True:
            c = self.peek()
            if c and c in '{"':
                parts.append(self.delimited())
            else:
                w = self.word("a value")
                parts.append(self.macros.get(w.lower(), w))
            if self.peek() != "#":
                return "".join(parts)
            self.i += 1

    def entries(self):
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "%":
                end = self.s.find("\n", self.i)
                self.i = len(self.s) if end < 0 else end
            elif c == "@":
                start = self.i
                self.i += 1
                kind = self.word("an entry type").lower()
                if kind in ("comment", "preamble"):
                    if self.peek() == "{":
                        self.delimited()
                    continue
                close = ")" if self.expect("{(", f"after @{kind}") == "(" else "}"
                key = None
                if kind != "string":
                    key = self.word("a citation key")
                    if self.peek() != close:
                        self.expect(",", f"after key '{key}'")
                fields = {}
                while self.peek() != close:
                    name = self.word("a field name").lower()
                    self.expect("=", f"after field '{name}'")
                    fields[name] = self.value()
                    if self.peek() != close:
                        self.expect("," + close, f"after field '{name}'")
                        if self.s[self.i - 1] == close:
                            self.i -= 1
                self.i += 1
                if kind == "string":
                    self.macros.update({k: v for k, v in fields.items()})
                else:
                    yield start, kind, key, fields
            else:
                self.i += 1


def detex(s):
    """Turn the LaTeX commonly found in BibTeX exports into plain Unicode."""
    s = re.sub(r"\\([&%$#_{}])", lambda m: chr(0xE000 + ord(m[1])), s)

    def accent(m):
        base = (m["b1"] or m["b2"]).lstrip("\\")
        return unicodedata.normalize("NFC", base + ACCENTS[m["a"]])

    letter = r"\\?[A-Za-z]"
    for names in (r"[\'`^\"~=.]\s*", r"[cvuHkr](?![A-Za-z])\s*"):
        a = names.replace(r"\s*", "").replace("(?![A-Za-z])", "")
        tail = r"(?![A-Za-z])\s*" if "cvu" in names else r"\s*"
        s = re.sub(rf"\\(?P<a>{a}){tail}(?:\{{\s*(?P<b1>{letter})\s*\}}|(?P<b2>{letter}))",
                   accent, s)
    s = re.sub(r"\\([A-Za-z]+)(?:\s+|\{\})?",
               lambda m: SYMBOLS.get(m[1], ""), s)
    s = re.sub(r"\\[,;:! ]", " ", s)
    s = s.replace("---", "—").replace("--", "–").replace("~", " ")
    s = re.sub(r"[{}$\\]", "", s)
    s = re.sub(r"[\ue000-\ue0ff]", lambda m: chr(ord(m[0]) - 0xE000), s)
    return " ".join(s.split())


def split_top(s, pattern):
    """Split on a regex, ignoring matches inside braces."""
    out, depth, last, i = [], 0, 0, 0
    rx = re.compile(pattern)
    while i < len(s):
        m = rx.match(s, i) if depth == 0 else None
        if m:
            out.append(s[last:i])
            i = last = m.end()
            continue
        depth += {"{": 1, "}": -1}.get(s[i], 0)
        i += 1
    return out + [s[last:]]


def authors(raw):
    names = []
    for person in split_top(raw, r"\s+and\s+"):
        if person.strip().lower() == "others":
            names.append("et al.")
            continue
        p = [detex(x) for x in split_top(person, ",")]
        # "Last, First" or "Last, Jr, First"
        names.append(" ".join(x for x in [p[-1], *p[:-1]] if x))
    return ", ".join(n for n in names if n)


def links(f):
    get = lambda k: re.sub(r"\\([&%#_~])", r"\1", f.get(k, "")).strip()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", get("doi"), flags=re.I)
    hal = get("hal_id")
    arxiv = ""
    if get("eprint") and (get("archiveprefix") or get("eprinttype") or "arxiv").lower() == "arxiv":
        arxiv = re.sub(r"^arxiv:", "", get("eprint"), flags=re.I)
    found = [
        ("PDF", get("pdf")),
        ("DOI", doi and f"https://doi.org/{doi}"),
        ("arXiv", arxiv and f"https://arxiv.org/abs/{arxiv}"),
        ("HAL", hal and f"https://hal.science/{hal}"),
        ("Code", get("code")),
    ]
    url = get("url")
    # Skip a url that only repeats one of the links above.
    if not (hal and hal in url) and not (doi and doi in url) and not (arxiv and arxiv in url):
        found.append(("Link", url))
    for label, u in found:
        if u and not re.match(r"https?://", u):
            raise BibError(f"{label} link must start with http:// or https://: {u}")
    return [{"label": l, "url": u} for l, u in found if u]


def keywords(raw):
    return [k for k in map(detex, re.split(";" if ";" in raw else ",", raw)) if k]


def bibtex(kind, key, f):
    """Rebuild a standalone entry (with @string macros already expanded)."""
    lines = [f"  {k} = {v if k == 'month' and v in MONTHS else '{' + v + '}'}"
             for k, v in f.items()]
    return f"@{kind}{{{key},\n" + ",\n".join(lines) + "\n}\n"


def month(f):
    raw = f.get("month", "").strip().lower()
    if raw[:3] in MONTHS:
        return MONTHS.index(raw[:3]) + 1
    if raw.isdigit():
        return int(raw)
    m = re.match(r"\d{4}-(\d{2})", f.get("date", ""))
    return int(m[1]) if m else 0


def convert(kind, key, f):
    year = re.match(r"\s*(\d{4})", f.get("year") or f.get("date", ""))
    missing = [k for k in ("title", "author") if not f.get(k, "").strip()]
    if not year:
        missing.append("year")
    if missing:
        raise BibError("missing or invalid " + ", ".join(missing))
    ls = links(f)
    venue = next((detex(f[k]) for k in
                  ("journal", "journaltitle", "booktitle", "school", "institution",
                   "howpublished", "publisher") if f.get(k)), "")
    if not venue and any(l["label"] in ("arXiv", "HAL") for l in ls):
        venue = "Preprint"
    return {"key": key, "title": detex(f["title"]), "authors": authors(f["author"]),
            "venue": venue, "year": int(year[1]), "month": month(f), "links": ls,
            "abstract": detex(f.get("abstract", "")),
            "keywords": keywords(f.get("keywords", "")),
            "bibtex": bibtex(kind, key, f),
            "filename": re.sub(r"[^A-Za-z0-9._-]+", "-", key) + ".bib"}


def main(argv):
    src = Path(argv[1]) if len(argv) > 1 else ROOT / "publications.bib"
    dst = Path(argv[2]) if len(argv) > 2 else ROOT / "data" / "publications.json"
    parser = Parser(src.read_text(encoding="utf-8-sig"))
    pubs, seen, errors = [], set(), []
    try:
        for pos, kind, key, fields in parser.entries():
            line = parser.s.count("\n", 0, pos) + 1
            if key.lower() in seen:
                errors.append(f"line {line}: duplicate key '{key}'")
            seen.add(key.lower())
            try:
                pubs.append(convert(kind, key, fields))
            except BibError as e:
                errors.append(f"line {line}: '{key}': {e}")
    except BibError as e:
        errors.append(str(e))
    if errors:
        for e in errors:
            print(f"{src.name}: {e}", file=sys.stderr)
        return 1
    pubs.sort(key=lambda p: (-p["year"], -p["month"]))
    years = []
    for p in pubs:
        if not years or years[-1]["year"] != p["year"]:
            years.append({"year": p["year"], "items": []})
        years[-1]["items"].append(p)
    dst.write_text(json.dumps({"years": years}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(f"{len(pubs)} publication(s) written to {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
