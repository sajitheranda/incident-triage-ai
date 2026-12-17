"""Evidence for authenticated inference: call the endpoint WITHOUT AWS SigV4 credentials.

Expected result: HTTP 403 (MissingAuthenticationToken / UnrecognizedClient), proving the endpoint
cannot be invoked anonymously. Compare with `python -m app.cli --ml endpoint ...` which succeeds
because boto3 signs the request with the caller's IAM credentials.
"""
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402

url = f"https://runtime.sagemaker.{settings.AWS_REGION}.amazonaws.com/endpoints/{settings.ENDPOINT_NAME}/invocations"
req = urllib.request.Request(url, data=json.dumps({"text": "VPN is down"}).encode(),
                             headers={"Content-Type": "application/json"}, method="POST")
print("POST", url, "(no AWS signature)")
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        print("UNEXPECTED SUCCESS:", resp.status, resp.read()[:200])
        sys.exit(1)
except urllib.error.HTTPError as e:
    print(f"Rejected as expected: HTTP {e.code} {e.reason}")
    print(e.read().decode()[:300])
