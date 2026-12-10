"""Tests for the inline citations: which [n] count as citations, and removing them."""

import time

import pytest

from app.citations import cited_numbers, strip_citations


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Bans first [1].", [1], id="one"),
        pytest.param("Bans first [2][1].", [1, 2], id="side-by-side"),
        pytest.param("Bans first [1, 3].", [1, 3], id="grouped"),
        pytest.param("Bans [2]. Picks [2].", [2], id="repeated"),
        pytest.param("[1] Bans come first.", [1], id="start-of-text"),
        pytest.param("Bans come first.\n[2] Then picks.", [2], id="start-of-line"),
        pytest.param("Bans first [9] and [0].", [], id="numbers-never-provided"),
        pytest.param("Bans first.", [], id="no-citations"),
        pytest.param("Use slot [ 1 ] or [a] or [^1].", [], id="not-citations"),
    ],
)
def test_cited_numbers(text, expected):
    assert cited_numbers(text, valid=[1, 2, 3]) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("The first player is players[1].", id="index-glued-to-a-word"),
        pytest.param("See [1](https://example.com/rules).", id="markdown-link"),
        pytest.param("Notes.\n\n[1]: https://example.com/rules", id="reference-definition"),
        pytest.param("Read `config[1]` and `[2]`.", id="inline-code"),
        pytest.param("```python\nteam = [1]\nbest = [2, 3]\n```", id="code-block"),
        pytest.param("```python\nteam = [1]", id="unclosed-code-block"),
    ],
)
def test_brackets_that_are_not_citations_are_ignored(text):
    assert cited_numbers(text, valid=[1, 2, 3]) == []
    assert strip_citations(text) == text


def test_citations_after_code_still_count():
    """Code is skipped, not everything after it."""
    text = "Use `players[1]` early [2].\n```\nx = [1]\n```\nThen rotate [3]."
    assert cited_numbers(text, valid=[1, 2, 3]) == [2, 3]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Bans come first [1].", "Bans come first.", id="with-the-space-before"),
        pytest.param("Bans first [1][3], then picks [2].", "Bans first, then picks.", id="many"),
        pytest.param("Bans first [1, 3].", "Bans first.", id="grouped"),
        pytest.param("[1] Bans come first.", " Bans come first.", id="start-of-text"),
        pytest.param("Bans come first.", "Bans come first.", id="no-citations"),
        pytest.param(
            "Use `players[1]` early [2].", "Use `players[1]` early.", id="code-left-alone"
        ),
    ],
)
def test_strip_citations(text, expected):
    assert strip_citations(text) == expected


def test_a_long_run_of_spaces_does_not_slow_down_the_search():
    """Anyone can send one: while it is searched, the server answers nobody else."""
    text = "a" + " " * 20_000 + "b [1]"
    start = time.perf_counter()
    assert strip_citations(text) == "a" + " " * 20_000 + "b"
    # A few milliseconds when the time grows with the length, seconds when it grows with
    # its square: the limit is far from both, so a slow machine cannot fail the test.
    assert time.perf_counter() - start < 1
