"""Incident triage workflow: ML routing + FM summary, with safety controls at every step.

    incident text
      -> [1] PII masking (local)                      raw PII never leaves this process
      -> [2] ML classification (SageMaker endpoint)   failure -> manual triage queue
      -> [3] FM summary (Bedrock + Guardrails)        failure -> degraded template summary
      -> [4] output validation (JSON schema)          invalid -> 1 repair attempt -> fallback
      -> [5] output safety check                      unsafe  -> blocked, not shown / not stored
"""
import logging

from app.fm_client import FMUnavailable, GuardrailBlocked
from app.ml_client import MLUnavailable
from app.output_safety import check_output
from app.pii import mask_pii
from app.prompts import REPAIR_PROMPT, user_prompt
from app.schemas import OutputValidationError, validate_output

log = logging.getLogger("triage")
MANUAL_QUEUE = "SERVICE_DESK_MANUAL_TRIAGE"
MAX_INPUT_CHARS = 5000


def _fallback_summary(masked_text, team):
    return {
        "summary": masked_text[:300],
        "impact": "Unknown - automatic summary unavailable.",
        "priority": "P3",
        "recommended_team": team,
        "next_steps": ["Service desk to review the ticket manually"],
        "handover_note": "Automatic summary unavailable; original (masked) description attached.",
    }


class TriageService:
    def __init__(self, ml_client, fm_client):
        self.ml, self.fm = ml_client, fm_client

    def process(self, incident_text):
        result = {"status": "ok", "warnings": []}
        text = (incident_text or "").strip()[:MAX_INPUT_CHARS]
        if not text:
            return {"status": "rejected", "warnings": ["empty incident text"]}

        # [1] PII masking
        masked = mask_pii(text)
        result["pii_masked"] = masked.counts
        result["masked_text"] = masked.text

        # [2] ML routing
        try:
            ml = self.ml.classify(masked.text)
            result["ml"] = ml
            team = ml["team"]
            if ml.get("needs_human_review"):
                result["warnings"].append("low ML confidence: human review recommended")
        except MLUnavailable as exc:
            log.warning("ML endpoint unavailable: %s", exc)
            result["ml"] = {"team": MANUAL_QUEUE, "error": "ml_unavailable"}
            result["status"] = "degraded"
            result["warnings"].append("ML endpoint unavailable: routed to manual triage queue")
            team, ml = MANUAL_QUEUE, {"team": MANUAL_QUEUE, "confidence": 0.0}

        # [3] + [4] FM call with validation and one repair attempt
        messages = [{"role": "user", "content": user_prompt(masked.text, ml["team"], ml.get("confidence", 0.0))}]
        summary = None
        try:
            for attempt in range(2):
                raw = self.fm.generate(messages)
                try:
                    summary = validate_output(raw)
                    break
                except OutputValidationError as exc:
                    log.warning("FM output invalid (attempt %d): %s", attempt + 1, exc)
                    result["warnings"].append(f"FM output invalid: {exc}")
                    messages += [{"role": "assistant", "content": raw},
                                 {"role": "user", "content": REPAIR_PROMPT.format(error=exc)}]
        except GuardrailBlocked as exc:
            result.update(status="blocked", fm=None, message="Request blocked by safety policy.")
            result["warnings"].append(str(exc))
            return result
        except FMUnavailable as exc:
            log.warning("FM unavailable: %s", exc)
            result["warnings"].append(f"FM unavailable: {exc}")

        if summary is None:
            result["status"] = "degraded"
            result["fm"] = _fallback_summary(masked.text, team if team != MANUAL_QUEUE else "APPLICATION")
            result["fm_source"] = "fallback_template"
            return result

        # [5] output safety
        violations = check_output(summary)
        if violations:
            log.warning("FM output blocked: %s", violations)
            result.update(status="blocked", fm=None, violations=violations,
                          message="Generated summary was blocked by the output safety policy.")
            return result

        result["fm"] = summary.model_dump()
        result["fm_source"] = "foundation_model"
        if ml.get("team") not in (MANUAL_QUEUE, summary.recommended_team):
            result["warnings"].append(
                f"ML ({ml['team']}) and FM ({summary.recommended_team}) disagree: ML routing is authoritative")
        return result
