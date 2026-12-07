# Code tour: what runs where

Start with `portal_lab/`: this is the application. `ops/` contains programs that
build, deploy or inspect it. **A script calling AWS does not mean that script is
running inside AWS.** The old `cloud/` directory mixed both roles; it has been
replaced by the directories below.

## Repository map

```text
portal.py                  One command entry point; run with --help
portal_lab/                Application code packaged for AWS
local/                     Local development launcher and HTTP server
static/                    Browser UI: HTML, JavaScript, CSS
ops/
  build/                   Generate assets and ZIPs; no AWS mutations
  infra/                   Administrator-run infrastructure and Context setup
  deploy/                  Release code to an existing stack and save checkpoints
  configure.py             Write a deployment configuration
  common.py                Load configuration and verify the target AWS account
  smoke.py                 Test the live HTTPS application
  usage.py                 Read visitor analytics
research/                  Original offline dataset/model preparation
tests/                    Automated regression and packaging checks
data/                     Frozen dataset, model coefficients and provenance
environments/             Deployment configuration (real values are ignored)
dist/                     Generated build output (ignored)
```

## Follow a production request

Read these files in this order:

1. [`static/app.js`](../static/app.js) sends the selected player, cutoff and question.
   CloudFront serves the UI from S3 and sends `/api/*` to the Web API Lambda.
2. [`portal_lab/api.py`](../portal_lab/api.py) is the **Web API Lambda** implementation.
   It establishes browser identity, validates requests, checks the daily budget,
   records analytics and calls AgentCore Runtime. Catalog and outcome lookups
   are served here without invoking the agent.
3. [`portal_lab/agent.py`](../portal_lab/agent.py) runs in **AgentCore Runtime**.
   It restores history, retrieves Context metadata, calls Bedrock and processes
   bounded tool requests. It returns the answer, selected player, graph and trace ID.
4. [`portal_lab/services.py`](../portal_lab/services.py) contains the agent's AWS
   adapters: Memory load/save, signed Gateway MCP calls and tracing spans.
5. [`portal_lab/tools.py`](../portal_lab/tools.py) is the **AnalysisTools Lambda**
   implementation invoked by Gateway. It dispatches approved tool operations.
6. [`portal_lab/engine.py`](../portal_lab/engine.py) performs deterministic
   statistics, ranking, contribution and similarity calculations using
   `data/explorer.json`. Bedrock does not perform this arithmetic.

Two supporting application files have distinct jobs:

| File | Runs in | Responsibility |
| --- | --- | --- |
| [`context_graph.py`](../portal_lab/context_graph.py) | AgentCore Runtime | Search/traverse AWS Context, format model references and attach separately labelled calculated evidence |
| [`analytics.py`](../portal_lab/analytics.py) | Web API Lambda | Anonymous daily counters and testing exclusions; collection failures do not break answers |

Dashboard interactions such as moving the date slider take the shorter path:
`app.js → api.py → agent.py → Gateway → tools.py → engine.py`. They request an
`overview` directly and do not call Bedrock or load conversation history.

## What is actually uploaded to AWS?

[`ops/build/artifacts.py`](../ops/build/artifacts.py) is the explicit packaging map.
Only the modules each executable needs are included:

| Artifact | Application modules | Data | AWS entry point |
| --- | --- | --- | --- |
| `agentcore.zip` | `agent`, `engine`, `services`, `context_graph`, `rules` | Research snapshot + checksum | `agent.py` wrapper starts `portal_lab.agent.app` under OpenTelemetry |
| `analysis-tools.zip` | `tools`, `engine` | Research snapshot | `tools_handler.handler` wrapper imports `portal_lab.tools.handler` |
| `web-api.zip` | `api`, `analytics` | Generated catalog, retrospective outcomes, runtime version | `handler.handler` wrapper imports `portal_lab.api.handler` |

The small wrappers are generated only inside ZIPs to preserve the existing AWS
entry-point configuration. They are not duplicate application implementations.
`ops/`, `local/`, `research/` and `tests/` are never included in these artifacts.
Runtime dependencies come from the pinned Linux ARM64/Python 3.13 lockfile.

## Local development

| File | Purpose |
| --- | --- |
| [`local/run.py`](../local/run.py) | Launch the local agent process and local HTTP server; stop its children on Ctrl-C |
| [`local/server.py`](../local/server.py) | Loopback-only FastAPI server serving `static/` and forwarding analysis to the local runtime |
| [`portal.py`](../portal.py) | Dispatch common tasks as Python modules from the repository root |

`python portal.py run` starts the guided, deterministic demo without AWS
credentials. Local mode uses the same agent and engine code, but does not
reproduce the production cookie/Memory/analytics path. Production free-form chat
and managed integrations are validated by the live smoke check.

## Build and release scripts

These execute on a laptop or GitHub Actions runner, not as request handlers.

| File under `ops/` | Purpose |
| --- | --- |
| `build/runtime.py` | Install pinned ARM64 dependencies and build the Runtime ZIP |
| `build/artifacts.py` | Define module manifests and reusable artifact assembly |
| `build/context_data.py` | Shared public table rows and definitions for Context ingestion and offline exports |
| `build/datasets.py` | Generate versioned CSV/ZIP downloads and their provenance manifest |
| `build/api_data.py` | Generate catalog/outcome JSON under ignored `dist/api/` |
| `build/api.py` | Package API code, generated lookups, runtime version and boto3 dependencies |
| `deploy/release.py` | Orchestrate checkpoint restore, tests, builds, code updates, checkpoint save and live smoke check |
| `deploy/update_runtime.py` | Upload the built Runtime artifact, update the existing runtime and record its version |
| `deploy/static_assets.py` | Publish static UI and dataset downloads without updating Runtime or Lambda |
| `deploy/deploy_web.py` | Update Web API code and static files, then invalidate CloudFront |
| `deploy/state_store.py` | Save/restore resource IDs and deployment checkpoints in private, versioned S3 |
| `smoke.py` | Exercise real HTTPS, tools, Bedrock, Context and Memory; mark requests as testing |
| `usage.py` | Read the private DynamoDB analytics report, excluding known test identities |
| `configure.py` | Write ignored per-deployer configuration; does not provision resources |
| `common.py` | Shared configuration loading and wrong-account protection |

`python portal.py deploy` changes the configured live AWS application. GitHub's
manual production workflow runs the same release module. Pushes and pull requests
run checks; a push alone does not deploy.

## Infrastructure scripts

These also run locally, using administrator credentials. Start with
`python portal.py bootstrap`; the smaller files are steps called by that
orchestrator, not a list of scripts to run manually in arbitrary order.

| File under `ops/infra/` | Resources or configuration handled |
| --- | --- |
| `bootstrap_stack.py` | Coordinate the full first deployment, certificate readiness and checkpoints |
| `bootstrap.py` | Base bucket, Runtime execution role and initial foundation resources |
| `provision_services.py` | Memory, Gateway, tools Lambda, scoped roles and observability delivery |
| `context_catalog.py` | Export research Parquet to S3; define Glue tables and configure Context integration |
| `curate_context.py` | Publish reviewed catalog nodes and relationships to AWS Context |
| `hosting.py` | API Lambda, quota table, CloudFront origins, WAF, DNS and static hosting |
| `secure_headers.py` | Attach response-header security policy to CloudFront |
| `provision_analytics.py` | Analytics table/permissions and private CloudFront access-log delivery |
| `bootstrap_ci.py` | Create scoped GitHub OIDC deployment permissions |
| `github_environment.py` | Configure the GitHub production environment and deployment variables |

Application releases do not automatically rerun infrastructure setup or rebuild
Context metadata. See [deployment details](deployment.md) for state recovery,
account-wide settings and the potential Terraform migration.

## Research and tests

[`research/prepare.py`](../research/prepare.py) preserves the original offline
transformation and model training. It requires separately collected source files
in the sibling `transfer-explorer-data/` directory and additional research
packages (`pandas`, `numpy`, `scikit-learn`). It is not needed to run or deploy the
checked-in snapshot. See [data provenance](../data/README.md).

`tests/` covers statistics/cutoffs, chat routing, Context provenance, managed
conversation isolation, analytics exclusions and deployment account checks.
`test_artifacts.py` additionally extracts all three application artifacts into
temporary directories and imports their real AWS entry points outside the source
checkout. This catches missing modules and broken relative data paths.

See the [testing guide](../tests/README.md) for per-module coverage, focused test
commands and the boundary between mocked tests and live AWS smoke checks.

## Commands to remember

```sh
python portal.py --help
python portal.py run
python portal.py test
python portal.py configure --account ... --zone-id ... --repository ...
python portal.py build
AWS_PROFILE=your-profile python portal.py bootstrap
AWS_PROFILE=your-profile python portal.py deploy
AWS_PROFILE=your-profile python portal.py usage --days 7
PORTAL_URL=https://pre-transfer.example.com python portal.py smoke
```

Advanced commands use `python -m ops.<area>.<module>`, for example
`python -m ops.deploy.state_store restore`. Run commands from the repository root.
Old root scripts and `cloud/*.py` paths have been replaced; use this guide or
`portal.py --help` when translating an older command or architecture diagram.

## Individual rules and retrieval provenance

`portal_lab/rules.py` holds the seven reviewed meanings and their applicable
tables. `ops/infra/rule_entities.py` publishes one managed Data-ontology `CONCEPT`
per rule, with stable IDs (`concept:portal_lab_rule_<name>`) and explicit
`RELATED_TO` links to its source table and applicable datasets. Bootstrap curation
calls this publisher; existing installations can run
`python -m ops.infra.rule_entities` using their configured AWS profile.

Each answer runs four bounded searches: the raw question against concept entities
(semantic, top 3), the question plus statistics/definitions terms (AUTO, top 5),
and fixed rules/definitions lookups (AUTO, top 5 each). The first distinct hit
from each search seeds one-hop traversal in both directions, up to four seeds
and 24 results per seed. Pagination availability is recorded; additional pages
are intentionally not fetched. The seven rule concepts are currently the only
concept entities published by this application.

Every node keeps all search routes (purpose, query, mode, rank, AWS score and
request ID) and traversal routes (seed, depth, ordered AWS path edges and request
ID). Scores are per-search relevance values, not confidence percentages.
Traversal never invents a score, and fixed lookups never count as question
matches. The UI shows rules not returned within the limits separately; absence
does not mean irrelevance. Older Memory messages retain their original graph
and display a missing-provenance explanation.

The model receives entity meanings, while the audit trail goes to the UI and
Memory. Retrieval paths describe how evidence was gathered, not internal model
reasoning or proof that a rule influenced the answer.
