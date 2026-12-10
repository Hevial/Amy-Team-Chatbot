"""
Inline citations: how an answer cites the documents it used, as [1] or [1, 3].

The answer is Markdown written by the model, so "[1]" can also mean something else: an
index in code (players[1]), a Markdown link ([1](https://...)) or a reference definition
("[1]: https://..."). Those are never read as citations.
"""

import re
from collections.abc import Collection

# Code, where nothing is a citation: ```blocks``` (closed or not) and `inline code`.
_CODE = r"```[\s\S]*?(?:```|\Z)|`[^`\n]*`"
# A reference definition line: "[1]: https://example.com".
_REFERENCE = r"^[ \t]*\[\d+\]:[^\n]*$"
# A citation, with the spaces before it (removed with it). Not glued to a word, which
# would make it an index (players[1]), and not followed by "(", which would make it a link.
# It can only start at the first of those spaces: trying from each one would take very long
# on a long run of spaces.
_CITATION = r"(?<![ \t])[ \t]*(?<!\w)\[(?P<numbers>\d+(?:[ \t]*,[ \t]*\d+)*)\](?!\()"

# Code and reference definitions are matched first, so a citation inside them is skipped.
_PATTERN = re.compile(f"(?P<skip>{_CODE}|{_REFERENCE})|{_CITATION}", re.MULTILINE)


def cited_numbers(text: str, valid: Collection[int]) -> list[int]:
    """The document numbers the text cites, sorted, ignoring numbers not in `valid`.

    The model sometimes cites a number that was never provided (a "[9]" with 5 documents):
    it points at nothing, so it is dropped.
    """
    found = set()
    for match in _PATTERN.finditer(text):
        if match.group("numbers"):
            found.update(int(number) for number in match.group("numbers").split(","))
    return sorted(found & set(valid))


def strip_citations(text: str) -> str:
    """Remove the citations, for example before reading the text aloud.

    Code, links and reference definitions are left as they are.
    """
    return _PATTERN.sub(lambda match: match.group("skip") or "", text)
