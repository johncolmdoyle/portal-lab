# Deployment design and operations

## Ownership

| Layer | Deployment mechanism |
| --- | --- |
| S3, IAM, ACM, Route53, CloudFront, WAF, DynamoDB, Lambda | Boto3 infrastructure bootstrap |
| AgentCore Runtime, Memory, Gateway and telemetry | Boto3 infrastructure bootstrap |
| Glue catalog and Context connection/agent context | Boto3 infrastructure bootstrap |
| Reviewed source schema, metric definitions and rules | Context CreateChangeSet curation |
| Python agent and tools, API, HTML/CSS/JS | GitHub Actions application release |

`ops/configure.py` creates an ignored config file. All infrastructure scripts use the
AWS credential chain and verify the STS caller account before changes. No named
profile is embedded in deployment scripts. Only us-east-1 is supported today.

## Checkpoints and recovery

The bootstrap records IDs after provisioning in `.aws-state.json` and
`.deployment.json`, then uploads checkpoints to the private deployment bucket at
`deployment/production/state.json`. S3 versioning is enabled. Checkpoints contain
resource identifiers, not credentials or user conversation records. A clean CI
checkout restores these files from S3 before making updates. **These checkpoints
are not Terraform state and do not provide Terraform-style drift reconciliation.**

On an existing installation, restore before running infrastructure setup:

```sh
python -m ops.deploy.state_store restore
python -m ops.infra.bootstrap_stack
```

For a first bootstrap failure, keep the local checkpoint files and rerun on the
same machine. A crash between an AWS creation and checkpoint write can require
recovering that resource ID with AWS CLI/console before rerunning. Do not delete
checkpoints and blindly bootstrap over existing named resources.

`ops/deploy/release.py` is for application releases. It does not grant itself IAM
permissions, modify DNS, recreate Memory, or publish changed Context definitions.
Infrastructure edits require the administrator bootstrap path and review.
The Context curation script seeds new contexts and reuses the recorded curation
checkpoint; it does not reconcile arbitrary edits/deletions of existing nodes.
Use explicit Context update/change sets for subsequent definition changes.

A release is sequential, not atomic. If interrupted, rerun it. Runtime changes
are checkpointed before the API rollout; session IDs include the runtime version
so existing conversations reach the new runtime while retaining their Memory ID.
For rollback, check out a known-good commit and run the release workflow again;
it publishes a new runtime version with that code. This does not roll back data
stored in Memory or infrastructure configuration.

## Account-wide settings and costs

The bootstrap enables Glue catalog discovery (`OPTED_IN`) and, if not already
configured, sets X-Ray's trace destination to CloudWatch Logs with 1% indexing.
It records prior settings in the checkpoint. These are account-wide prerequisites,
so review them before installing into an account shared with other applications.
It does not restore them automatically on removal, because other workloads may
have started using them.

AWS charges apply: Bedrock inference, AgentCore runtime/Memory/Gateway, AWS Context,
WAF, CloudFront, S3 and telemetry. There is no promise of a free-tier-only setup.
The application caps chat requests at 200/day globally, applies IP rate limits
(20 chat requests/5 minutes and 300 API requests/5 minutes), and reserves five API
Lambda concurrent executions. Those limits are **not an AWS spending cap**.
Configure AWS Budgets for your own account. Memory events expire after 30 days.

Private S3 content and the IAM-authenticated Lambda URL are reached through
CloudFront origin access controls. Public visitors can ask questions and create
anonymous conversations. The demo does not include registration, tenant login,
enterprise authorization, or production-grade abuse prevention.

## Validation status

Unit tests cover cutoff arithmetic, matching, conversation isolation, tool
routing and Context retrieval failure/provenance. The [GitHub deployment run](https://github.com/johncolmdoyle/portal-lab/actions/runs/47591910733)
succeeded against the existing live instance on December 5, 2026 (runtime v12),
including live Bedrock, Gateway, Context and Memory smoke checks. All 27 tests passed. A second empty AWS account has not
been provisioned as part of this migration; fresh-account bootstrap is provided
but is not claimed as independently end-to-end verified. Bedrock availability,
service quotas, DNS ownership and organization policies can require account setup.

## Terraform migration

Recommended future boundary:

1. Manage long-lived AWS resources, IAM policies and DNS in Terraform.
2. Use a versioned remote S3 backend with locking; keep state out of Git.
3. Import the existing resources, inspect the first plan, and resolve any proposed
   replacements before applying. Protect the data bucket and Memory from deletion.
4. Decide whether Terraform or the release job owns each runtime/Lambda artifact
   reference. Avoid having two systems overwrite the same attributes.
5. Keep Context dataset exports and curated graph publication as versioned data
   migrations. Check provider support for Context when implementing the migration.
6. Separate the privileged infrastructure role from the current application-only
   OIDC release role. Review plans in pull requests; apply from the protected branch.

This release intentionally does not introduce an untested Terraform layer around
SDK calls or imply that the live infrastructure has been imported into Terraform.

## Removal

There is no automatic destroy command. Disable the deployment workflow first.
Use the checkpoint inventory to remove only Portal Lab resources: CloudFront/DNS,
WAF/OACs, API and analysis Lambdas, Gateway targets/Gateway, Runtime, Context
connection/agent context, Glue database, Memory, usage table, dedicated roles and
telemetry deliveries. Disable CloudFront before deleting it. Preserve/export any
conversations or data you want to keep. Delete the versioned S3 bucket only after
reviewing all object versions. Do not remove the shared GitHub OIDC provider or
undo account-wide telemetry/discovery settings without checking other workloads.
