import argparse
import os
import subprocess
import sys
from pathlib import Path

import mlflow

from agent.prompts import INVESTIGATION_AGENT_PROMPT

PROJECT_ROOT = Path(__file__).parents[1]

parser = argparse.ArgumentParser()
parser.add_argument("--name", default="workspace.default.cyber_agent_prompt")
parser.add_argument("--alias", default="production")
parser.add_argument("--message", default="Registered from agent/prompts.py")
parser.add_argument("--version", type=int, help="Evaluate and promote this registered version instead of registering a new one")
args = parser.parse_args()

if args.version is None:
    version = mlflow.genai.register_prompt(
        name=args.name, template=INVESTIGATION_AGENT_PROMPT, commit_message=args.message
    ).version
    print(f"Registered {args.name} version {version}")
else:
    version = args.version

prompt_uri = f"prompts:/{args.name}/{version}"
print(f"Evaluating {prompt_uri} before moving @{args.alias}")
evaluation = subprocess.run(
    [sys.executable, "-m", "pytest", "-m", "eval", "-q"],
    cwd=PROJECT_ROOT,
    env={**os.environ, "AGENT_PROMPT_URI": prompt_uri},
)
if evaluation.returncode != 0:
    sys.exit(f"Evaluation failed: version {version} stays registered and @{args.alias} does not move")

mlflow.genai.set_prompt_alias(args.name, alias=args.alias, version=version)
print(f"{args.name} version {version} is now @{args.alias}")
