# Single agent system

A cybersecurity investigation agent built with LangGraph and MLflow, taken from
local development to a Databricks Model Serving endpoint. It covers the steps
of an agent's life cycle on Databricks: build and debug it locally, test its
tools, evaluate its answers with LLM judges, register it in Unity Catalog and
deploy it.

## Prerequisites

- A Databricks workspace with Unity Catalog and Model Serving.
  - The agent calls the `databricks-gpt-oss-120b` model that Databricks
    provides in each workspace. You can change it with `DBX_LLM_ENDPOINT_NAME`,
    or swap `ChatDatabricks` in `src/core/agent_factory.py` for any LLM that
    LangChain supports.
- The Databricks CLI, logged in with a profile (`databricks auth login`).
- Python 3.11+ and [`uv`](https://github.com/astral-sh/uv).
- `make`.

## Development life cycle

<p align="center">
  <img src="docs/lifecycle.png" alt="Agent development life cycle" width="300">
</p>

1. **Develop locally.**
   - The agent is a LangGraph graph.
   - Tools are in `src/core/tools.py` and the system prompt is in `src/core/prompts.py`.
   - `make run-local` starts `langgraph dev` and opens the
     [Agent Chat UI](https://docs.langchain.com/oss/python/langchain/ui), so you
     can chat with the agent and watch each step.
2. **Test and evaluate.**
   - Unit tests check the tools on their own.
   - The evaluation runs the agent on sample requests and scores the answers
     with LLM judges from MLflow 3, plus a code check that each report stays
     under 150 words for each IP address and has no tables. The results go to an MLflow experiment in
     your workspace, where you can review each answer and its score.
3. **Log and register.** MLflow logs the agent's code, settings and
   dependencies as a model and registers it in Unity Catalog.
4. **Deploy.** `databricks.agents.deploy()` serves the registered model on a
   Model Serving endpoint that scales to zero when idle, and creates a review
   app where people can chat with it.

## Project structure

- `src/agent_system.py`: builds the agent and wraps it for MLflow. MLflow
  logs this file as the model.
- `src/deploy.py`: logs the model, registers it in Unity Catalog and deploys it.
- `src/core/`
  - `config.py`: settings, read from `.env` or environment variables.
  - `agent_factory.py`: creates the agent.
  - `tools.py`: the agent's tools.
  - `prompts.py`: the system prompt.
- `src/mlflow_utils/responses_agent.py`: wraps the LangGraph agent as an
  MLflow `ResponsesAgent`, the interface that Databricks agent endpoints use.
- `tests/unit/`: tool tests.
- `tests/evaluation/`: the LLM-judge evaluation.

## What the agent does

The agent helps a security analyst look into a suspicious IP address. It
decides which tool to call, reads the result and writes a short report with a
risk level, the main findings and the next steps.

### Tools

- **IP reputation check:** returns an abuse score, the owner, the country and
  the report history for an IP address.
- **Current time:** returns the current UTC time, so the report can say when
  the check was made.

### Mock data

The IP reputation tool returns fixed AbuseIPDB-style answers for five IP
addresses, so the project runs without an API key and the tests give the same
result each time. Any other IP address returns "not in database".

## Setup

1. Install the dependencies:

   ```bash
   make install
   ```

2. Copy `.env.example` to `.env` and set your profile. MLflow 3.7 doesn't read
   `DATABRICKS_CONFIG_PROFILE` when the tracking URI is just `databricks`, so
   put the profile name in both MLflow URIs as well:

   ```bash
   DATABRICKS_CONFIG_PROFILE=<profile>
   MLFLOW_TRACKING_URI=databricks://<profile>
   MLFLOW_REGISTRY_URI=databricks-uc://<profile>
   ```

   The evaluation and deploy steps load `.env` for the project settings, but
   the Databricks SDK reads `DATABRICKS_CONFIG_PROFILE` only from the
   environment, so export the three values in your shell too.

## Run locally

```bash
make run-local
```

## Tests

```bash
make test-unit   # tool tests, no workspace needed
make test-eval   # LLM-judge evaluation, needs the workspace
make test        # both
```

The evaluation passes when it completes, and you read the scores in the MLflow
experiment (`/Shared/single-agent-system-exp` by default).

## Deploy

```bash
make deploy
```

This logs a new model version, registers it as
`workspace.default.single_agent_system` and deploys it to
`single-agent-system-endpoint`. The endpoint takes up to 15 minutes to be
ready.

Model Serving installs the packages from `uv.lock` with its own minimum
versions on top, for example `certifi>=2026.10.19`. If the endpoint fails with
`Container build failed. Cause: user_pip_resolution`, read the build logs to
find the package, update it with `uv lock --upgrade-package <package>` and
deploy again:

```bash
databricks serving-endpoints build-logs single-agent-system-endpoint \
  workspace-default-single_agent_system_<version> --profile <profile>
```

When the endpoint is ready, query it:

```bash
databricks api post /serving-endpoints/single-agent-system-endpoint/invocations --profile <profile> \
  --json '{"input": [{"role": "user", "content": "Investigate the following IP Address: 3.92.45.47"}]}'
```

Use `databricks api post` rather than `databricks serving-endpoints query`. The
`query` command drops the agent's `output` field and prints only the response
ID.

Each deploy adds a version to the endpoint and keeps the earlier ones loaded
at 0% traffic, so you can roll back by moving traffic. Old versions still
count against your serving quota: on a free-tier workspace, the third version
failed with "Quota Exceeded" until an old one was removed with
`databricks serving-endpoints update-config`.

The endpoint scales to zero when it's idle. To remove it:

```bash
databricks serving-endpoints delete single-agent-system-endpoint --profile <profile>
```

For new agents, Databricks now recommends the Agent Bricks CLI, which deploys
to Agent Runtime instead of Model Serving. Deploying with `agents.deploy()` is
still supported. See
[Deploy an agent](https://docs.databricks.com/aws/en/generative-ai/agent-framework/deploy-agent).

[databricks-agent-runtime](../databricks-agent-runtime/) deploys the same agent
to Agent Runtime and compares each stage of the life cycle.
