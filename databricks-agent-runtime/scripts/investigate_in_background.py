import argparse
import json
import sys
import time
import uuid

import httpx
from databricks.sdk import WorkspaceClient

parser = argparse.ArgumentParser()
parser.add_argument("request", help='What to investigate, for example "Investigate 1.10.16.5"')
parser.add_argument("--app", default="agent-bricks-cyber-agent")
parser.add_argument("--url", help="Call this base URL without Databricks auth, such as http://localhost:8000")
parser.add_argument("--poll-seconds", type=float, default=2)
args = parser.parse_args()

if args.url:
    base_url, headers = args.url, {}
else:
    workspace = WorkspaceClient()
    base_url, headers = workspace.apps.get(args.app).url, workspace.config.authenticate()

invocation_id = str(uuid.uuid4())
with httpx.Client(base_url=base_url, headers=headers, timeout=30) as client:
    accepted = client.post(
        "/api/invocations",
        json={
            "id": invocation_id,
            "session_id": invocation_id,
            "input": [{"role": "user", "content": args.request}],
            "background": True,
        },
    )
    accepted.raise_for_status()
    status_url = accepted.json()["status_url"]
    print(f"Accepted with HTTP {accepted.status_code}. Polling {status_url}", file=sys.stderr)

    while (invocation := client.get(status_url).raise_for_status().json())["status"] in ("queued", "active"):
        time.sleep(args.poll_seconds)

if invocation["status"] != "completed":
    sys.exit(json.dumps(invocation.get("error"), indent=2))

print(invocation["output"]["output"][-1]["content"])
