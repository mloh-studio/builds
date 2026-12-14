# Cybersecurity investigation agent on Agent Runtime

An agent that investigates IP addresses. You give it one or more addresses, and
it replies with a short report in Markdown: a risk level, the evidence and
actions for each address, and one next step with a deadline. It looks the addresses up in the
[GreyNoise Community API](https://docs.greynoise.io/docs/using-the-greynoise-community-api)
and the [Spamhaus DROP list](https://www.spamhaus.org/blocklists/do-not-route-or-peer/),
neither of which needs an API key.

The same deployed agent serves two kinds of caller:

- People, through its chat page.
- Other systems, such as an enterprise assistant or a job, through its HTTP
  API. They get the same text.

It is built with the Agent Bricks CLI and deployed on Databricks Agent Runtime
as a Databricks App. It started as the agent in
[databricks-single-agent-system](../databricks-single-agent-system/), which
runs on Model Serving.

```mermaid
flowchart LR
    person["Security engineer<br/>(chat page)"]
    system["Job or another system<br/>(API, service principal)"]

    subgraph app["Databricks App: agent-bricks-cyber-agent"]
        api["/api/invocations"]
        agent["LangGraph agent"]
    end

    model["Unity Gateway<br/>gpt-oss-120b"]
    sources["GreyNoise and<br/>Spamhaus DROP"]
    prompt["Prompt Registry<br/>cyber_agent_prompt@production"]
    traces["MLflow traces"]

    person --> api
    system --> api
    api --> agent
    agent --> model
    agent --> sources
    agent -.->|loads| prompt
    agent -.->|writes| traces
```

## What a caller gets back

The last message of a reply is the report, as Markdown text:

```markdown
**1.10.16.5: High risk**
- The address is on the Spamhaus DROP list (SBL256894).

Actions:
- Block the address at the firewall.

**Next step:** Block 1.10.16.5 at the firewall within 1 hour.

Sources: GreyNoise, Spamhaus DROP.
```

A message with nothing to investigate, such as "hi", gets a sentence that asks
what to investigate, and no lookups.

The reply is text, not JSON, because every caller so far reads it as text: a
person, or an assistant's model. When a caller's code needs fields, for example
to open a ticket when the risk is High, the plan is a second, small model call
that turns the text into JSON with a schema.

## Decisions

| Decision | Instead of | Why | What it costs |
|---|---|---|---|
| Agent Runtime | Model Serving | A redeploy took 37 seconds against 5 min 28 s on Model Serving, and the local run is the same server as the deployed app | No numbered app versions: a rollback is a redeploy of an earlier commit. The Agent Bricks CLI is Beta |
| A code agent | A Genie Agent | The job needs outside lookups, a fixed report schema and calls from service principals. Genie Agents work on Unity Catalog data, and their MCP tools can't be used by service principals | It isn't listed on Genie One's Agents page. Engineers find it under Discover as an app shared with them |
| A Markdown reply in a fixed format | A structured report (`response_format`) | Every caller so far reads text. Forcing structure meant forcing a tool call on every turn, so "hi" got a report, and `gpt-oss-120b` ignored the forced call and broke | Code can't read fields from the reply. The evaluation finds risk levels in the text by their fixed format |
| `gpt-oss-120b` | Qwen 3.5 122B or Llama 4 Maverick | It passed the evaluation in 3 of 3 runs. Qwen's reasoning leaked into its answers ([databricks-ai-bridge#815](https://github.com/databricks/databricks-ai-bridge/issues/815)), and Llama sometimes wrote a tool call as text instead of making it | It was slower: in evaluation runs side by side it took 4.5 to 5.5 minutes, the others about 3.5 |
| The prompt in the MLflow Prompt Registry, with the text kept in git | The prompt only in code | A prompt change needs no redeploy, and a version reaches `production` only after it passes the evaluation | The app's service principal needs `MANAGE` on the schema, because Unity Catalog has no read-only grant for prompts |
| Risk levels checked in code, and an LLM judge only for the next step | LLM judges for everything | Risk levels follow written rules, so code checks them exactly. A judge misread one of those rules | Each evaluation case lists its expected risk levels, and the check depends on the prompt's report format |

## What's in this project

- `agent/agent.py`: the LangGraph agent from the template, with the model and
  the prompt.
- `agent/prompts.py`: the investigation steps, risk rules and report format.
- `agent/tools/ip_reputation.py`: `check_ip_reputation`.
- `scripts/register_prompt.py`: registers the prompt, evaluates it and moves
  the `production` alias only if the evaluation passes.
- `scripts/investigate_in_background.py`: calls the agent the way a job would.
- `tests/unit/`: tool tests with the HTTP calls faked.
- `tests/evaluation/`: the evaluation, with fixed tool data so each run grades
  the same evidence.
- `runtime/`, `ui/` and the rest of `tests/`: from the `agentbricks init`
  template.

## Prerequisites

- A Databricks workspace with Databricks Apps.
- The Databricks CLI, logged in with a profile (`databricks auth login`).
- [`uv`](https://github.com/astral-sh/uv) and Python 3.11+.
- The Agent Bricks CLI: `uv tool install databricks-agentbricks`.

## Run locally

Copy `.env.example` to `.env`, set `DATABRICKS_CONFIG_PROFILE` to your
profile, then:

```bash
uv sync
agentbricks -p <profile> dev
```

Open `http://localhost:8000` to chat.

## Test

```bash
uv run pytest
```

The evaluation calls the model and logs to MLflow in your workspace:

```bash
DATABRICKS_CONFIG_PROFILE=<profile> \
MLFLOW_TRACKING_URI=databricks://<profile> \
MLFLOW_REGISTRY_URI=databricks-uc://<profile> \
uv run pytest -m eval
```

It sends five requests, including "hi", and passes when every reply has the
expected risk levels, names the items it couldn't check, and ends with a next
step with a deadline.

## Deploy

Register the prompt and deploy:

```bash
DATABRICKS_CONFIG_PROFILE=<profile> \
MLFLOW_TRACKING_URI=databricks://<profile> \
MLFLOW_REGISTRY_URI=databricks-uc://<profile> \
uv run python scripts/register_prompt.py

agentbricks -p <profile> deploy
```

The script stops without moving the `production` alias if the evaluation
fails. To change only the prompt later, run the script again: the app picks up
the new version without a redeploy.

The app's service principal must be able to read the prompt. Find its
application ID with `databricks apps get agent-bricks-cyber-agent`, then run
this in a SQL editor:

```sql
GRANT USE CATALOG ON CATALOG workspace TO `<application-id>`;
GRANT USE SCHEMA, EXECUTE, CREATE FUNCTION, MANAGE
  ON SCHEMA workspace.default TO `<application-id>`;
```

These grants let the app change any object in `workspace.default`. That is
acceptable for a demo. Elsewhere, put the prompt in a schema of its own.

`agentbricks deploy` adds workspace IDs to `app.yaml`. Don't commit them.

## Use the deployed agent

People: give them `CAN USE` on the app `agent-bricks-cyber-agent`. They open
its URL, or find it in Genie One under Discover.

Systems: call `POST <app-url>/api/invocations` with an OAuth token. A
personal access token isn't accepted. The script below sends the request in
background mode, polls until the run finishes and prints the report. Run it
as a service principal that has `CAN USE` on the app:

```bash
DATABRICKS_HOST=<workspace-url> \
DATABRICKS_CLIENT_ID=<service-principal-application-id> \
DATABRICKS_CLIENT_SECRET=<service-principal-oauth-secret> \
uv run python scripts/investigate_in_background.py "Investigate 1.10.16.5 and 10.0.0.8"
```

To run it as yourself, set `DATABRICKS_CONFIG_PROFILE=<profile>` instead. Add
`--url http://localhost:8000` to call a local server.

## Remove it

```bash
agentbricks -p <profile> deployments delete agent-bricks-cyber-agent
```

## Further reading

- [Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime)
- [Agent Bricks CLI](https://docs.databricks.com/aws/en/agents/custom-agents/agent-bricks-cli)
- [Query deployed agents](https://docs.databricks.com/aws/en/agents/query-llms)
