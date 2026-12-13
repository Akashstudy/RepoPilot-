"""Parse optional model self-assessments without exposing metadata in the draft."""
import re

INSTRUCTION = (
    " End with a separate plain-text line in the format CONFIDENCE: <number>. "
    "Replace <number> with your estimate from 0 to 1 of how well the sources support "
    "your answer. Use a low value when evidence is incomplete. Never copy a score from the input."
)

_MARKER = "CONFIDENCE:"


def answer_parts(tokens):
    """Stream ordinary text immediately, holding a possible score line across chunks."""
    pending = ""
    at_start = True
    for token in tokens:
        for part in token.splitlines(keepends=True):
            pending += part
            line = pending.lstrip().upper()
            if at_start and (_MARKER.startswith(line) or line.startswith(_MARKER)):
                if not pending.endswith("\n") and len(pending) <= 64:
                    continue
                if line.startswith(_MARKER) and len(pending) <= 64:
                    continue
            yield pending
            at_start = pending.endswith("\n")
            pending = ""

    marker, _, value = pending.strip().partition(":")
    if marker.upper() != "CONFIDENCE" or ":" not in pending:
        if pending:
            yield pending
        return None
    value = value.strip()
    if re.fullmatch(r"(?:0|1)(?:\.\d+)?|\.\d+", value) and float(value) <= 1:
        return float(value)
    return None
