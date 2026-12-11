"""Simple, deterministic writing-quality metrics.

These are heuristics, not a full ASD-STE100 checker. They exist to show
whether extra tokens change the text in the direction the skill asks for.
"""

import re

WEASEL_WORDS = {
    "very", "significantly", "robust", "seamless", "seamlessly", "various",
    "some", "soon", "dramatically", "greatly", "highly", "extremely",
}
NON_STE_WORDS = {
    "utilize", "utilise", "utilizes", "utilized", "initiate", "initiates",
    "initiated", "facilitate", "facilitates", "facilitated", "leverage",
    "leverages", "leveraged", "commence", "prior to", "in order to",
}
BE_VERBS = r"(?:am|is|are|was|were|be|been|being)"
IRREGULAR_PARTICIPLES = (
    "built|done|made|run|set|sent|kept|held|found|given|taken|shown|known|"
    "written|seen|chosen|broken|driven|hidden|written|thrown|put|cut|read|"
    "left|lost|paid|split|shut|spent|told|won"
)
PASSIVE_RE = re.compile(
    rf"\b{BE_VERBS}\s+(?:\w+ly\s+)?(?:\w+ed|{IRREGULAR_PARTICIPLES})\b",
    re.IGNORECASE,
)
ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}s?\b")
# Tokens that look like acronyms but are not worth expanding.
ACRONYM_ALLOW = {
    "OK", "UTC", "API", "URL", "ID", "IDs", "CSV", "HTTP", "HTTPS", "JSON",
    "GB", "MB", "KB", "TB", "AM", "PM", "UI", "PR", "CPU", "SQL",
}


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)  # code blocks
    text = re.sub(r"`[^`]*`", " CODE ", text)                  # inline code
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)       # links
    text = re.sub(r"^\s*#+\s.*$", "", text, flags=re.MULTILINE)  # headings
    text = re.sub(r"[*_]{1,3}", "", text)                       # emphasis
    return text


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences. Each list item or table row counts as one."""
    units = []
    for line in strip_markdown(text).splitlines():
        line = line.strip()
        if not line or set(line) <= set("|-: "):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", line)
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", line):
            if re.search(r"[A-Za-z]", part):
                units.append(part.strip())
    return units


def words(sentence: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'’/.%$-]*", sentence)


def unexpanded_acronyms(text: str) -> list[str]:
    """Acronyms whose first use is not next to a parenthesised expansion."""
    plain = strip_markdown(text)
    seen, missing = set(), []
    for m in ACRONYM_RE.finditer(plain):
        tok = m.group(0).rstrip("s") if m.group(0).endswith("s") and len(m.group(0)) > 2 else m.group(0)
        if tok in seen or tok in ACRONYM_ALLOW or len(tok) < 2:
            continue
        seen.add(tok)
        before = plain[max(0, m.start() - 2):m.start()]
        after = plain[m.end():m.end() + 2]
        # "service level objective (SLO)" or "SLO (service level objective)"
        if before.endswith("(") or after.startswith(" (") or after.startswith("("):
            continue
        missing.append(tok)
    return missing


def score(text: str) -> dict:
    sents = split_sentences(text)
    lengths = [len(words(s)) for s in sents]
    lower = text.lower()
    all_words = re.findall(r"[a-z']+", lower)
    n_words = sum(lengths)
    lines = [l for l in text.splitlines() if l.strip()]
    bullets = [l for l in lines if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", l)]
    passive = sum(len(PASSIVE_RE.findall(s)) for s in sents)
    return {
        "q_words": n_words,
        "q_sentences": len(sents),
        "q_avg_sentence_len": round(n_words / len(sents), 2) if sents else 0,
        "q_max_sentence_len": max(lengths, default=0),
        "q_pct_over_25": round(100 * sum(l > 25 for l in lengths) / len(sents), 1) if sents else 0,
        "q_pct_over_20": round(100 * sum(l > 20 for l in lengths) / len(sents), 1) if sents else 0,
        "q_passive_per_100_sent": round(100 * passive / len(sents), 1) if sents else 0,
        "q_unexpanded_acronyms": len(unexpanded_acronyms(text)),
        "q_weasel_words": sum(w in WEASEL_WORDS for w in all_words),
        "q_non_ste_words": sum(lower.count(w) for w in NON_STE_WORDS),
        "q_pct_bullet_lines": round(100 * len(bullets) / len(lines), 1) if lines else 0,
    }


if __name__ == "__main__":
    import json
    import sys

    print(json.dumps(score(open(sys.argv[1]).read()), indent=2))
