"""Local PII detection and masking (first layer, BEFORE any data leaves the application).

Bedrock Guardrails is the second layer (see infra/create_guardrail.py). Raw PII values are never
logged or returned: only the masked text and counts per entity type.
"""
import re
from dataclasses import dataclass, field

# Order matters: more specific patterns first.
PATTERNS = {
    "EMAIL": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "CARD": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "LK_NIC": re.compile(r"\b(?:\d{12}|\d{9}[VvXx])\b"),
    "PHONE": re.compile(r"(?<!\w)(?:\+94|0)[\s-]?7\d[\s-]?\d{3}[\s-]?\d{4}\b|(?<!\w)\+\d{1,3}[\s-]?\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}\b"),
    "EMPLOYEE_ID": re.compile(r"\bEMP-\d{4,6}\b"),
    "PASSWORD": re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]\s*\S+"),
    "AWS_KEY": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
}

# Names: catch "Contact <Name Surname>" / "reported by <Name Surname>" style mentions.
# Only the keyword is case-insensitive; the name itself must be Capitalised Words.
NAME_CONTEXT = re.compile(r"\b((?i:contact|reported by|caller|call|ask|email|user|engineer))\s+"
                          r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b")


def _luhn_ok(digits):
    nums = [int(d) for d in digits][::-1]
    total = sum(nums[0::2]) + sum(sum(divmod(2 * d, 10)) for d in nums[1::2])
    return total % 10 == 0


@dataclass
class MaskResult:
    text: str
    counts: dict = field(default_factory=dict)

    @property
    def found(self):
        return sum(self.counts.values()) > 0


def mask_pii(text):
    counts = {}

    def sub(entity, pattern, s, validator=None):
        def repl(m):
            if validator and not validator(m.group(0)):
                return m.group(0)
            counts[entity] = counts.get(entity, 0) + 1
            return f"[{entity}]"
        return pattern.sub(repl, s)

    out = text
    for entity, pattern in PATTERNS.items():
        validator = (lambda v: _luhn_ok(re.sub(r"\D", "", v))) if entity == "CARD" else None
        out = sub(entity, pattern, out, validator)

    def name_repl(m):
        counts["NAME"] = counts.get("NAME", 0) + 1
        return f"{m.group(1)} [NAME]"
    out = NAME_CONTEXT.sub(name_repl, out)
    return MaskResult(out, counts)


def contains_pii(text):
    return mask_pii(text).found
