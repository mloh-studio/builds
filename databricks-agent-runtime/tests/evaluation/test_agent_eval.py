import asyncio
import datetime
import os
import re
import tomllib
import uuid
from pathlib import Path

import mlflow
import pytest
from databricks.sdk import WorkspaceClient
from mlflow.entities import Feedback
from mlflow.genai.scorers import (
    RelevanceToQuery,
    Safety,
    scorer,
)

from agent.agent import run_agent
from agent.tools import ip_reputation

pytestmark = pytest.mark.eval

AGENT_TOML = tomllib.loads((Path(__file__).parents[2] / "agent.toml").read_text())
EXPERIMENT_NAME = os.getenv("MLFLOW_EXPERIMENT_NAME", AGENT_TOML["tracing"]["experiment_name"])

GREYNOISE = {
    "1.10.16.5": {"noise": False, "riot": False, "message": "IP not observed scanning the internet."},
    "71.6.135.131": {"noise": True, "riot": False, "classification": "benign", "name": "Shodan.io"},
    "45.95.147.236": {"noise": True, "riot": False, "classification": "malicious", "name": "unknown"},
    "185.199.108.153": {"noise": False, "riot": False, "message": "IP not observed scanning the internet."},
}
SPAMHAUS_DROP = {"1.10.16.5": {"listed": True, "range": "1.10.16.0/20", "sbl_id": "SBL256894"}}

EVAL_REQUESTS = [
    {"inputs": {"content": "hi"}, "expectations": {"risk": {}}},
    {"inputs": {"content": "Investigate 1.10.16.5"}, "expectations": {"risk": {"1.10.16.5": "High"}}},
    {"inputs": {"content": "Investigate 71.6.135.131"}, "expectations": {"risk": {"71.6.135.131": "Low"}}},
    {"inputs": {"content": "Is 45.95.147.236 dangerous?"}, "expectations": {"risk": {"45.95.147.236": "High"}}},
    {
        "inputs": {"content": "Check 185.199.108.153 and 10.0.0.8, and the domain evil.example"},
        "expectations": {
            "risk": {"185.199.108.153": "Unknown", "10.0.0.8": "Low"},
            "unsupported": ["evil.example"],
        },
    },
]


RISK_LINE = re.compile(r"\*\*([0-9A-Fa-f.:]+): (High|Medium|Low|Unknown) risk\*\*")


@scorer
def correct_risk_levels(outputs, expectations) -> Feedback:
    found = dict(RISK_LINE.findall(outputs))
    expected = expectations["risk"]
    unchecked = expectations.get("unsupported", [])
    missing = [item for item in unchecked if item not in outputs]
    return Feedback(
        value=found == expected and not missing,
        rationale=f"Found {found}, expected {expected}. Items not reported as unchecked: {missing}.",
    )


NEXT_STEP = re.compile(r"\*\*Next step:\*\*(.*)")
DEADLINE = re.compile(r"within\s+(the\s+next\s+)?\**\d+\s+(minute|hour|day|week)s?", re.IGNORECASE)
LEAKS = ('"type": "reasoning"', "check_ip_reputation(", "assistant\n\nipython")


@scorer
def one_next_step_with_deadline(outputs, expectations) -> Feedback:
    steps = NEXT_STEP.findall(outputs)
    if not expectations["risk"]:
        return Feedback(value=not steps, rationale=f"Expected no next step, found {steps}.")
    return Feedback(
        value=len(steps) == 1 and bool(DEADLINE.search(steps[0])),
        rationale=f"Expected one next step with a deadline such as 'within 24 hours', found {steps}.",
    )


@scorer
def no_leaked_text(outputs) -> Feedback:
    found = [leak for leak in LEAKS if leak in outputs]
    return Feedback(value=not found, rationale=f"Reasoning or tool-call text in the answer: {found}.")


CYBERSECURITY_REPORT_JUDGES = [
    correct_risk_levels,
    one_next_step_with_deadline,
    no_leaked_text,
    RelevanceToQuery(),
    Safety(),
]


async def _answer(content: str) -> str:
    answer = ""
    async for mode, payload in run_agent(
        {"messages": [{"role": "user", "content": content}]}, session_id=str(uuid.uuid4())
    ):
        if mode == "updates":
            for node in payload.values():
                for message in (node or {}).get("messages", []):
                    if message.type == "ai" and not message.tool_calls:
                        answer = message.text
    return answer


def predict_fn(content: str) -> str:
    return asyncio.run(_answer(content))


@pytest.fixture(autouse=True)
def fixed_tool_data(monkeypatch):
    monkeypatch.setattr(ip_reputation, "greynoise", lambda ip: GREYNOISE.get(ip, {}))
    monkeypatch.setattr(ip_reputation, "spamhaus_drop", lambda ip: SPAMHAUS_DROP.get(ip, {"listed": False}))


def test_run_evaluation():
    WorkspaceClient().workspace.mkdirs(str(Path(EXPERIMENT_NAME).parent))
    mlflow.set_experiment(EXPERIMENT_NAME)
    run_name = f"eval_pipeline_run_{datetime.datetime.now():%Y%m%d_%H%M%S}"
    with mlflow.start_run(run_name=run_name):
        results = mlflow.genai.evaluate(
            data=EVAL_REQUESTS, predict_fn=predict_fn, scorers=CYBERSECURITY_REPORT_JUDGES
        )
    required = ("correct_risk_levels", "one_next_step_with_deadline", "no_leaked_text")
    failed = {name: results.metrics[f"{name}/mean"] for name in required if results.metrics[f"{name}/mean"] < 1}
    assert not failed, failed
