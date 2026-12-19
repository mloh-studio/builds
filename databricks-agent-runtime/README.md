# Cybersecurity investigation agent on Agent Runtime

This agent investigates IP addresses. You give it one or more addresses, and
it replies with a short report in Markdown. For each address, the report gives
a risk level, the evidence and the actions. It ends with one next step and a
deadline.

The agent gets its evidence from the
[GreyNoise Community API](https://docs.greynoise.io/docs/using-the-greynoise-community-api)
and the [Spamhaus DROP list](https://www.spamhaus.org/blocklists/do-not-route-or-peer/).
These sources do not need an API key.

The agent runs on Databricks Agent Runtime as a Databricks App. The Agent
Bricks CLI creates and deploys the project. People use the chat page. Other
systems, such as a job, call the HTTP API and get the same report.

The server, `DurableAgentServer`, keeps the state of each run in the Runtime
Store. This is a Lakebase Postgres database that `agentbricks deploy` creates.
On your laptop, the state is in memory.

![A security engineer and a job both reach DurableAgentServer in the app agent-bricks-cyber-agent, which calls the LangGraph agent](images/01-two-ways-in.svg)

## Example

Request:

```text
Investigate 1.10.16.5
```

Reply:

```markdown
**1.10.16.5: High risk**
- The address is on the Spamhaus DROP list (SBL256894).

Actions:
- Block the address at the firewall.

**Next step:** Block 1.10.16.5 at the firewall within 1 hour.

Sources: GreyNoise, Spamhaus DROP.
```

If a message has nothing to investigate, such as "hi", the agent asks what to
investigate.

## Project structure

```text
agent/agent.py                        the LangGraph agent, with the model and the prompt
agent/prompts.py                      the investigation steps, risk rules and report format
agent/tools/ip_reputation.py          the check_ip_reputation tool
scripts/register_prompt.py            registers and evaluates the prompt, then moves the production alias
scripts/investigate_in_background.py  calls the agent the way a job would
tests/unit/                           tool tests with the HTTP calls faked
tests/evaluation/                     the evaluation, with fixed tool data
runtime/, ui/                         the server and chat page from the agentbricks init template
images/                               the diagram in this README
agent.toml                            the deployment name and the MLflow experiment for traces
```

## Prerequisites

- A Databricks workspace with Databricks Apps.
- The Databricks CLI, logged in with a profile (`databricks auth login`).
- [`uv`](https://github.com/astral-sh/uv) and Python 3.11 or later.
- The Agent Bricks CLI: `uv tool install databricks-agentbricks`.

## Set the profile

Set your Databricks profile one time in each terminal. All the commands in this
README use this variable:

```bash
export DATABRICKS_CONFIG_PROFILE=<profile>
```

To see your profiles, run `databricks auth profiles`.

## Run locally

1. Write the profile to `.env`. This command replaces an existing `.env` file:

```bash
echo "DATABRICKS_CONFIG_PROFILE=$DATABRICKS_CONFIG_PROFILE" > .env
```

2. Install the packages and start the server:

```bash
uv sync
agentbricks -p "$DATABRICKS_CONFIG_PROFILE" dev
```

3. Open `http://localhost:8000` and send a message to the agent.

## Test

Run the unit tests:

```bash
uv run pytest
```

Run the evaluation. It calls the model and writes the results to MLflow in
your workspace:

```bash
MLFLOW_TRACKING_URI="databricks://$DATABRICKS_CONFIG_PROFILE" \
MLFLOW_REGISTRY_URI="databricks-uc://$DATABRICKS_CONFIG_PROFILE" \
uv run pytest -m eval
```

The evaluation sends five requests, including "hi". Each reply must have the
expected risk levels and name the items that the agent could not check. It must also end
with a next step that has a deadline.

## Deploy

Register the prompt, then deploy the app. The script writes the prompt to Unity
Catalog as `workspace.default.cyber_agent_prompt`:

```bash
MLFLOW_TRACKING_URI="databricks://$DATABRICKS_CONFIG_PROFILE" \
MLFLOW_REGISTRY_URI="databricks-uc://$DATABRICKS_CONFIG_PROFILE" \
uv run python scripts/register_prompt.py

agentbricks -p "$DATABRICKS_CONFIG_PROFILE" deploy
```

If the evaluation fails, the script stops and does not move the `production`
alias. To change only the prompt, run the script again. The app then uses the
new version, and you do not deploy again.

The app's service principal must have permission to read the prompt. Get its
application ID:

```bash
databricks apps get agent-bricks-cyber-agent --profile "$DATABRICKS_CONFIG_PROFILE"
```

Then run these statements in a SQL editor:

```sql
GRANT USE CATALOG ON CATALOG workspace TO `<application-id>`;
GRANT USE SCHEMA, EXECUTE, CREATE FUNCTION, MANAGE
  ON SCHEMA workspace.default TO `<application-id>`;
```

Unity Catalog has no read-only grant for prompts. Thus, these grants let the
app change any object in `workspace.default`. If this is not a demo, put the
prompt in a separate schema.

`agentbricks deploy` adds workspace IDs to `app.yaml`. Do not commit them.

## Use the deployed agent

### Chat page

Give each person `CAN USE` on the app `agent-bricks-cyber-agent`. They can open
the app URL, or find the app in Genie One under Discover.

### API

Call `POST <app-url>/api/invocations` with an OAuth token. The app does not
accept personal access tokens.

`scripts/investigate_in_background.py` is an example. It sends a request in
background mode, waits until the run is complete, and prints the report. Run
the script as a service principal that has `CAN USE` on the app:

```bash
env -u DATABRICKS_CONFIG_PROFILE \
DATABRICKS_HOST=<workspace-url> \
DATABRICKS_CLIENT_ID=<service-principal-application-id> \
DATABRICKS_CLIENT_SECRET=<service-principal-oauth-secret> \
uv run python scripts/investigate_in_background.py "Investigate 1.10.16.5 and 10.0.0.8"
```

`env -u` removes the profile for this command, so that the script uses the
service principal. To run the script as yourself, use only the last line. To
call a local server, add `--url http://localhost:8000`.

## Remove the deployment

```bash
agentbricks -p "$DATABRICKS_CONFIG_PROFILE" deployments delete agent-bricks-cyber-agent
```

## Related

- [databricks-single-agent-system](../databricks-single-agent-system/): the
  same agent on Model Serving.
- [Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime)
- [Agent Bricks CLI](https://docs.databricks.com/aws/en/agents/custom-agents/agent-bricks-cli)
- [Query deployed agents](https://docs.databricks.com/aws/en/agents/query-llms)
