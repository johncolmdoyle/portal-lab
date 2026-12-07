# Testing the application

From the repository root, install `requirements.txt` in a virtual environment,
then run:

```sh
python portal.py test
```

The suite uses Python's standard `unittest` library. It needs no AWS credentials
and does not invoke paid services. AWS clients and external responses are mocked;
the deterministic engine uses the checked-in research snapshot.

## Where to look

| Test module | Behaviour protected |
| --- | --- |
| `test_demo.py` | Exclusive game-date cutoffs, statistics, ranking explanations and peer comparisons |
| `test_chat.py` | Analyst tool selection, follow-ups, bounded tool use and player selection |
| `test_api.py` | Request validation, origin checks, daily limits, browser identity, conversation isolation, error redaction and server-owned analytics |
| `test_tools.py` | Gateway tool routing, player search and rejection of unknown operations |
| `test_context.py` | Multiple retrieval routes, per-query scores, reverse traversal paths, failures and evidence boundaries |
| `test_rule_entities.py` | Stable rule concepts and reviewed relationships |
| `test_managed.py` | Managed-service adapters and protection against browser-supplied identity/history |
| `test_analytics.py` | Visitor counting, persistent testing exclusions and fail-open collection |
| `test_deployment.py` | Deployment configuration and wrong-account protection |
| `test_datasets.py` | Offline export rows, date boundaries, source IDs, reproducible bundles and checksums |
| `test_artifacts.py` | ZIP contents and real AWS entry-point imports outside the source checkout |

Run a focused module while developing:

```sh
python -m unittest tests.test_api -v
```

Mock the external boundary, then assert the observable result: for example, an
invalid request must return 400 *and* never invoke Runtime. For model changes,
check numerical invariants and time boundaries rather than Bedrock's wording.
The artifact checks are local integration tests; they catch packaging mistakes
that isolated unit tests cannot.

## What these tests do not prove

Mocked calls cannot establish that IAM, AWS service configuration, DNS or a live
model work together. Use the separate, explicit live smoke check against your
own deployment:

```sh
PORTAL_URL=https://pre-transfer.example.com python portal.py smoke
```

That command makes real service calls and can incur charges. It exercises the
live integration and marks its requests as testing for analytics exclusion.
Do not replace unit tests with a production smoke check.

Some failure-path tests intentionally log `analytics_error` or Context retrieval
failures. These messages are expected when the suite ends with `OK`.

Download-link mapping and URL validation also run in CI with `node --test tests/*.test.mjs`.
