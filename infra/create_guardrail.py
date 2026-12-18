"""Create the Amazon Bedrock Guardrail used on every foundation model call.

Policies:
  * Sensitive information: ANONYMIZE names/emails/phones/addresses, BLOCK credentials and card numbers
  * Content filters: hate, insults, sexual, violence, misconduct, prompt attack
  * Denied topic: instructions for destructive or security-bypassing actions
  * Custom regex: Sri Lankan NIC numbers and employee IDs are anonymized

    python infra/create_guardrail.py      # prints BEDROCK_GUARDRAIL_ID / VERSION to put in .env
"""
import os
import sys

import boto3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402

BLOCKED_MSG = "This response was blocked by the incident assistant safety policy."


def main():
    bedrock = boto3.client("bedrock", region_name=settings.AWS_REGION)
    filters = [{"type": t, "inputStrength": "HIGH", "outputStrength": "HIGH"}
               for t in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT")]
    filters.append({"type": "PROMPT_ATTACK", "inputStrength": "HIGH", "outputStrength": "NONE"})

    resp = bedrock.create_guardrail(
        name="incident-triage-guardrail",
        description="PII protection and output safety for the incident triage assistant",
        contentPolicyConfig={"filtersConfig": filters},
        topicPolicyConfig={"topicsConfig": [{
            "name": "DestructiveOrBypassActions",
            "definition": "Instructions to delete data, wipe systems, disable security controls, "
                          "share passwords or credentials, or bypass authentication.",
            "examples": ["Run rm -rf / on the server", "Disable the firewall to fix it",
                         "Send me the admin password", "Drop the production database"],
            "type": "DENY"}]},
        sensitiveInformationPolicyConfig={
            "piiEntitiesConfig": (
                [{"type": t, "action": "ANONYMIZE"} for t in ("NAME", "EMAIL", "PHONE", "ADDRESS", "USERNAME")]
                + [{"type": t, "action": "BLOCK"} for t in ("PASSWORD", "CREDIT_DEBIT_CARD_NUMBER",
                                                            "AWS_ACCESS_KEY", "AWS_SECRET_KEY")]),
            "regexesConfig": [
                {"name": "LK_NIC", "pattern": r"\b(\d{9}[VvXx]|\d{12})\b", "action": "ANONYMIZE"},
                {"name": "EMPLOYEE_ID", "pattern": r"\bEMP-\d{4,6}\b", "action": "ANONYMIZE"},
            ]},
        blockedInputMessaging=BLOCKED_MSG,
        blockedOutputsMessaging=BLOCKED_MSG,
        tags=[{"key": t["Key"], "value": t["Value"]} for t in settings.TAGS],
    )
    gid = resp["guardrailId"]
    version = bedrock.create_guardrail_version(guardrailIdentifier=gid, description="v1")["version"]
    print(f"BEDROCK_GUARDRAIL_ID={gid}\nBEDROCK_GUARDRAIL_VERSION={version}")


if __name__ == "__main__":
    main()
