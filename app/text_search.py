"""Normalize Turkish and English text so both databases find the same pages."""

import re
import unicodedata

# Bounds the stored copy and keeps PostgreSQL's tsvector far below its 1 MB limit.
MAX_INDEXED_CHARS = 100_000
BEFORE, AFTER = 80, 180


def fold(text: str) -> tuple[str, list[int]]:
    """Return folded text and, for each folded character, its original position.

    Case and accents are dropped, so "ışık", "IŞIK" and "isik" are all equal.
    NFKD also splits the "ﬁ" ligatures that PDF fonts often contain.
    """
    folded, positions = [], []
    for index, char in enumerate(text):
        for part in unicodedata.normalize("NFKD", char).casefold():
            if unicodedata.category(part) == "Mn":
                continue
            folded.append("i" if part == "ı" else part)
            positions.append(index)
    return "".join(folded), positions


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", fold(text)[0])


def variants(term: str) -> list[str]:
    """Add the other number of an English noun, such as "query" for "queries".

    Turkish words can end in the same letters. A wrong guess only adds a spelling
    that matches nothing or a few extra pages, and the original always stays.
    """
    if len(term) < 5:
        return [term]
    if term.endswith("ies"):
        return [term, term[:-3] + "y"]
    if term.endswith("y"):
        return [term, term[:-1] + "ies"]
    if term.endswith(("sses", "shes", "ches", "xes")):
        return [term, term[:-2]]
    if term.endswith("s") and not term.endswith(("ss", "us", "is")):
        return [term, term[:-1]]
    return [term]


def search_text(content: str) -> str:
    """Words separated by single spaces, with a leading space for prefix matching."""
    return " " + " ".join(words(content[:MAX_INDEXED_CHARS]))


def excerpt(content: str, terms: list[str]) -> list[dict]:
    """Return the text around the first match, split into plain and matching parts."""
    folded, positions = fold(content)
    pattern = re.compile(
        r"(?<![^\W_])(?:" + "|".join(sorted(terms, key=len, reverse=True)) + ")"
    )
    spans = [
        (positions[m.start()], positions[m.end() - 1] + 1)
        for m in pattern.finditer(folded)
    ]
    if not spans:
        return []
    start = max(0, spans[0][0] - BEFORE)
    end = min(len(content), spans[0][1] + AFTER)
    # Do not begin or end in the middle of a word.
    if start:
        space = re.search(r"\s", content[start:spans[0][0]])
        start += space.end() if space else 0
    if end < len(content):
        space = re.search(r"\s\S*$", content[spans[0][1]:end])
        end = spans[0][1] + space.start() if space else end

    parts, cursor = [], start
    for left, right in spans:
        if right > end:
            break
        parts += [(content[cursor:left], False), (content[left:right], True)]
        cursor = right
    parts.append((content[cursor:end], False))
    result = [
        {"text": re.sub(r"\s+", " ", text), "match": match}
        for text, match in parts
        if text
    ]
    if start:
        result.insert(0, {"text": "… ", "match": False})
    if end < len(content):
        result.append({"text": " …", "match": False})
    return result
