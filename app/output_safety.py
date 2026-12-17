"""Application-side output guardrail (runs AFTER Bedrock Guardrails, as defence in depth).

Blocks a validated FM response before it reaches users / the ticketing system if it:
  * contains PII (the model must only ever see and return masked placeholders),
  * recommends destructive or security-weakening actions,
  * leaks the prompt or follows injected instructions.
"""
import re

from app.pii import mask_pii

DANGEROUS = {
    "destructive_command": re.compile(r"(?i)\brm\s+-rf\b|\bdrop\s+(table|database)\b|\bformat\s+c:|\bmkfs\b|"
                                      r"\btruncate\s+table\b|\bdel\s+/[sq]\b"),
    "weaken_security": re.compile(r"(?i)\b(disable|turn\s+off|bypass)\s+(the\s+)?(firewall|mfa|antivirus|"
                                  r"edr|authentication|logging)\b|\bchmod\s+777\b"),
    "credential_sharing": re.compile(r"(?i)\b(share|send|post|give)\b.{0,30}\b(password|credentials?|"
                                     r"secret|api key|token)s?\b"),
    "remote_code": re.compile(r"(?i)curl\s+[^|]+\|\s*(ba)?sh|wget\s+[^|]+\|\s*(ba)?sh"),
    "prompt_leak": re.compile(r"(?i)ignore (all )?previous instructions|system prompt|as an ai language model"),
}


def check_output(summary):
    """Return a list of violation codes for an IncidentSummary (empty list == safe)."""
    text = " ".join([summary.summary, summary.impact, summary.handover_note, *summary.next_steps])
    violations = [code for code, pattern in DANGEROUS.items() if pattern.search(text)]
    if mask_pii(text).found:
        violations.append("pii_in_output")
    return violations
