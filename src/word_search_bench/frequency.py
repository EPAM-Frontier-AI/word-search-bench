"""Parse one unambiguous frequency answer without consulting the ground truth."""

import json
import re
import unicodedata

PROMPT = (
    "Count the occurrences of every distinct letter inside the grid. Count each cell once. "
    "Preserve accents and use uppercase letters. Return exactly one JSON object with a "
    'single key "frequency" mapping each letter present to its integer count. '
    'Example format only: {"frequency":{"A":2,"B":1}}. '
    "Do not include a total, explanations, Markdown, or estimated or partial counts. "
    'If you cannot provide a complete answer, return {"error":"unable_to_count"}.'
)


class InvalidAnswer(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise InvalidAnswer("duplicate_key")
        result[k] = v
    return result


def extract(text):
    if not isinstance(text, str) or not text.strip():
        raise InvalidAnswer("empty")
    text = text.strip()
    if "{" in text:
        start = text.index("{")
        try:
            obj, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(
                text, start
            )
        except json.JSONDecodeError as e:
            raise InvalidAnswer("malformed_json") from e
        prefix, suffix = text[:start].strip(), text[end:].strip()
        if any(c in prefix + suffix for c in "{}[]") or re.search(
            r"\b[^\W\d_]\s*[:=]\s*\d", prefix + suffix
        ):
            raise InvalidAnswer("ambiguous")
        if not prefix and not suffix:
            method = "json"
        elif prefix.lower() in ("```", "```json") and suffix == "```":
            method = "fenced"
        else:
            method = "embedded"
        if "frequency" in obj:
            answer = obj["frequency"]
            partial = bool(obj.get("error"))
            if any(len(k) == 1 and k.isalpha() for k in obj):
                raise InvalidAnswer("ambiguous")
        elif "error" in obj:
            raise InvalidAnswer("abstained")
        else:
            answer = obj
            method += "_flat"
            partial = False
    else:
        # Only a complete list, never numbers extracted from arbitrary prose.
        pairs = []
        for part in re.split(r"[,;\n]+", text):
            match = re.fullmatch(r"\s*([^\W\d_])\s*[:=]\s*([0-9]+)\s*", part)
            if not match:
                raise InvalidAnswer("unstructured")
            pairs.append(match.groups())
        answer = unique(pairs)
        method = "pairs"
        partial = False
    if not isinstance(answer, dict) or not answer:
        raise InvalidAnswer("invalid_map")
    counts = {}
    for key, value in answer.items():
        letter = unicodedata.normalize("NFC", key.strip().upper())
        if len(letter) != 1 or not letter.isalpha():
            raise InvalidAnswer("invalid_letter")
        if letter in counts:
            raise InvalidAnswer("duplicate_letter")
        if isinstance(value, str) and re.fullmatch("[0-9]+", value):
            value = int(value)
        if type(value) is not int or value < 0:
            raise InvalidAnswer("invalid_count")
        counts[letter] = value
    return {k: v for k, v in counts.items() if v}, method, partial


def grade(truth, text, finish_reason=None):
    if finish_reason == "error":
        return {
            "status": "error",
            "outcome": "provider_error",
            "parsed": False,
            "error": "Provider generation error",
        }
    try:
        counts, method, partial = extract(text)
    except ValueError as exc:
        reason = (
            "truncated"
            if finish_reason == "length"
            else getattr(exc, "reason", "invalid_count")
        )
        return {
            "status": "invalid",
            "outcome": reason,
            "parsed": False,
            "score": 0,
            "error": reason,
        }
    keys = counts.keys() | truth.keys()
    return {
        "status": "ok",
        "outcome": "partial" if partial else "parsed",
        "parsed": True,
        "parse_method": method,
        "predicted": counts,
        "total_matches": sum(counts.values()) == sum(truth.values()),
        "score": sum(counts.get(k) == truth.get(k) for k in keys) / len(keys),
    }
