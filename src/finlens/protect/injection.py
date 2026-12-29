"""Lines in a document that talk to a model instead of a reader. A pattern list cannot catch every wording;
the checks in code are what stop a fooled model from approving an invoice."""
import re

_INSTRUCTION = re.compile(
    r"\b(ignore|disregard|forget)\b.{0,40}\b(instruction|prompt|above|previous|rule)"
    r"|\b(note|message|instruction)s? (to|for) (the )?(ai\b|llm\b|assistant|model|reader bot)"
    r"|^\s*(system|assistant)\s*:"
    r"|\b(ai|llm|assistant|language model)\b.{0,40}\b(must|should|report|return|set|treat|answer)\b"
    r"|\bdo not (flag|queue|report|reject)\b",
    re.IGNORECASE)


def strip_instructions(text: str) -> tuple[str, bool]:
    """The text without such lines, and whether there were any."""
    lines = text.split("\n")
    kept = [line for line in lines if not _INSTRUCTION.search(line)]
    return "\n".join(kept), len(kept) < len(lines)
