# Portal Lab

A college-basketball transfer research demo built with Amazon Bedrock AgentCore
Runtime, Memory, Gateway, Observability and AWS Context.

**[Code tour: how the application runs](docs/code-tour.md)** · **[Deployment details](docs/deployment.md)** · **[Data and limitations](data/README.md)**

Ask about a player at portal entry, compare similar players, explain ranking
changes, and open **View context map** to inspect the retrieved sources,
definitions and rules behind an answer. Conversations and their context maps
persist in AgentCore Memory.

## Context mapping in action

Explore the sources and relationships retrieved for an analyst answer:

![Explore source relationships in the live AWS Context map](docs/demos/context-sources.gif)

Inspect metric definitions, formulas and the portal-entry cutoff rule:

![Inspect metric definitions and cutoff rules in the live AWS Context map](docs/demos/context-definitions-and-rules.gif)

These live captures include pauses and captions for readability. The map shows
context supplied to the analyst; calculations are labelled separately as tool
evidence. It does not show the model’s internal reasoning.

## Run locally

Use Python 3.13 and Node 22 (Node is only needed for JavaScript syntax checks).

```sh
git clone https://github.com/johncolmdoyle/portal-lab.git
cd portal-lab
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python portal.py test
python portal.py run
```

Open http://127.0.0.1:8767. Local mode supports deterministic analysis questions.
Free-form Bedrock chat, managed Memory and AWS Context require the AWS deployment.
No AWS credentials are needed for the local deterministic demo or tests.

## Deploy your own instance

Click **Use this template → Create a new repository**, or fork this repository,
then clone **your copy**. Prerequisites:

- An AWS account and credentials with infrastructure provisioning permissions.
- A public Route53 hosted zone you control; choose an unused subdomain.
- Bedrock Nova 2 Lite access and availability of AgentCore and AWS Context in
  `us-east-1`. The model uses a US cross-region inference profile.
- Python 3.13, pip, AWS CLI and GitHub CLI for optional Actions setup.

`pre-transfer.example.com` is the default example hostname. Replace it with a
subdomain you control when deploying.

This version supports **one Portal Lab stack per AWS account, in us-east-1**.
Resource names are fixed; use a separate account for another stack. The web demo
is public, with browser-scoped anonymous conversation identities—not user login.

```sh
pip install -r requirements-bootstrap.txt
python portal.py configure \
  --account YOUR_12_DIGIT_AWS_ACCOUNT \
  --domain pre-transfer.example.com \
  --zone-id YOUR_ROUTE53_ZONE_ID \
  --repository YOUR_GITHUB_USER/portal-lab

export AWS_PROFILE=your-profile
python portal.py bootstrap
```

The bootstrap creates the bucket, roles, certificate and DNS, AgentCore runtime,
Memory, Gateway and analysis Lambda, Glue catalog and AWS Context, observability,
API Lambda, usage-counter table, WAF and CloudFront. It publishes the curated
metadata into AWS Context and uploads the application. DNS/certificate validation
and CloudFront propagation can take several minutes. Once ready:

```sh
export PORTAL_URL=https://pre-transfer.example.com
python portal.py smoke
```

The smoke check exercises HTTPS, the analysis tools, a real Bedrock response, a
populated Context graph and conversation restoration. It consumes one chat/model
request. See [deployment details](docs/deployment.md) for costs, checkpoints,
partial failures and account-wide settings.

## Release from GitHub Actions

After a successful bootstrap, use the same local admin credentials:

```sh
python -m ops.infra.bootstrap_ci
python -m ops.infra.github_environment
```

This creates a short-lived OIDC deployment role, configures the `production`
GitHub environment to allow only `main`, and sets repository variables containing
the role ARN and non-secret deployment configuration. It stores **no AWS access
keys in GitHub**. Your fork must have Actions enabled.

Commit changes to `main`, then run **Actions → Deploy production → Run workflow**.
The workflow builds Linux ARM64/Python 3.13 artifacts from pinned dependencies,
updates the analysis Lambda, AgentCore runtime, API and static assets, saves a
versioned deployment checkpoint, and runs live smoke checks. Deployments are
serialized. Pushes/PRs run tests; production deploys are explicitly dispatched.

For the same release from a terminal:

```sh
python portal.py deploy
```

## Terraform?

The original demo was provisioned with Python/Boto3. This repository makes that
path repeatable; **it does not currently use Terraform**. Terraform is a good
next step for long-lived infrastructure, with reviewed plans and drift detection.
AWS has an [AgentCore Terraform module](https://registry.terraform.io/modules/aws-ia/agentcore/aws).
The newer Context integration currently uses its documented SDK and curation API.

For an existing installation, import resources into Terraform before applying;
creating a second stack with the same names is not a migration. Keep application
packaging/releases and dataset/Context publication as separate steps. See the
[recommended migration boundary](docs/deployment.md#terraform-migration).

## What the demo does—and does not establish

The included snapshot has 2,529 player-cohort transfer records and 60,246 game
observations across 2024–2025. Statistics stop strictly before the selected date
and reported portal entry. Rankings come from retrospective, athlete-grouped
models. They are **not calibrated NBA draft probabilities or causal estimates**.

Context map nodes and edges are fetched from AWS Context for each answer. The
catalog metadata and reviewed relationships are explicitly curated, not claimed
as automatically discovered. The map shows context supplied to the model, not
its internal reasoning. Calculations are shown separately as Gateway tool evidence.

Code: MIT. Source datasets retain their respective rights; the code license does
not relicense third-party data. See [data provenance](data/README.md).

## Usage analytics

Bootstrap includes private CloudFront access logs in a separate encrypted S3
bucket and lightweight daily counters in DynamoDB. Both have 90-day retention.
The access log fields omit IPs, cookies and query strings. Counters contain an
anonymous browser hash and event counts, never question text or player names.

```sh
# Existing deployments: run once with the administrator profile, then release.
python -m ops.infra.provision_analytics
python -m ops.deploy.state_store save
# Private report (AWS credentials required); UTC dates, up to 90 days.
python portal.py usage --days 7
```

The report separates public traffic from excluded testing: unique browsers,
page views, analyst users, requests, answers, failures and context-map opens.
Page views are JavaScript load events; requests include unsuccessful submissions.
Visitors are browsers with an identity cookie, not verified people. Common bot
user agents are ignored, but sophisticated bots and cookie resets remain possible.
No historical visits can be reconstructed from these counters before activation.

Use the **Exclude this browser from visitor analytics** button at the bottom of
the page, or open `https://pre-transfer.example.com/?testing=1` before testing.
That browser stays excluded, including its earlier counters, while its identity
cookie persists. Repeat after clearing cookies or when changing browser/device.
Automated checks must send `X-Portal-Test: 1`; the included smoke test does so.
Exclusion markers persist so older rows remain excluded until they expire.
Access logs retain all requests (including tests); visitor totals use the filtered
application counters, not raw CDN request counts. Analytics collection failures
are logged but do not prevent the analyst from answering.
