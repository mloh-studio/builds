# mloh

Small, working Databricks projects, most with a write-up on
[my blog](https://mloh.hashnode.dev). Each folder is a separate project with its
own README, setup steps and clean-up.

## Projects

### [Zerobus Ingest, end to end](databricks-zerobus/)

Streams events from outside Databricks into a Unity Catalog table with Zerobus
Ingest, then cleans them up with a Lakeflow pipeline. The infrastructure is
Terraform and a Databricks Asset Bundle.

Blog: [When to skip Kafka and Event Hubs with Databricks Zerobus Ingest](https://mloh.hashnode.dev/databricks-zerobus-ingest-vs-kafka-event-hubs)

### [Tables, views and pipelines](databricks-tables-views-pipelines/)

A small booking platform on `samples.wanderbricks` that uses every Databricks
table and view type, with a live pipeline, a daily job, a dashboard, data tests
and pipeline unit tests.

Blog:
- [I built every Databricks table type. Here is what I would keep](https://mloh.hashnode.dev/databricks-tables-views-pipelines-explained)
- [I tried unit tests for Databricks pipelines. Here is what got in the way](https://mloh.hashnode.dev/databricks-pipeline-unit-tests)

### [Pipeline remediation agent](databricks-pipeline-remediation-agent/)

A Databricks App that receives pipeline failure notifications, sorts the
error, and asks an LLM to explain what went wrong and what to change. It posts
the failures that a retry won't solve to a Microsoft Teams channel.

### [Single agent system](databricks-single-agent-system/)

A cybersecurity investigation agent built with LangGraph, taken from local
development to a Databricks agent endpoint. It has unit tests for its tools,
LLM-as-a-judge evaluation logged to MLflow, and registers the agent in Unity
Catalog before it is deployed.

### [Agent Runtime](databricks-agent-runtime/)

An IP investigation agent built with the Agent Bricks CLI and deployed to
Agent Runtime. It replies with a short Markdown risk report, through a chat
page for people and an API for other systems, and its prompt reaches
production only after it passes an evaluation.

### [Agent ops](databricks-agent-ops/) (work in progress)

Starting points for an agent app and an MCP server on Databricks Apps, built
from the Databricks templates.

## Running a project

Open the project's folder and follow its README. You need a Databricks
workspace and the Databricks CLI, and each README lists anything else the
project needs.

## License

[Apache License 2.0](LICENSE)
