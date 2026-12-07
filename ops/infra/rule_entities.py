"""Publish seven independently searchable rule concepts and reviewed source links."""

import hashlib
import json
from urllib.parse import quote
from portal_lab.rules import RULES, RULE_TABLES, RULE_GROUP, rule_id


def operations(account, region):
    """Use the managed Data ontology's CONCEPT type, not pretend Glue columns.

    RELATED_TO edges are explicitly curated links, never inferred by the model.
    The legacy rules table remains as a downloadable source and group entry point.
    """

    def typed(values):
        return {
            k: {"stringListValue" if isinstance(v, list) else "stringValue": v}
            for k, v in values.items()
        }

    def table(name):
        return "glueTable:" + quote(
            f"arn:aws:glue:{region}:{account}:table/portal_lab_context/{name}", safe=""
        )

    result = []
    for name, definition in RULES.items():
        result.append(
            {
                "put": {
                    "properties": typed(
                        {
                            "nodeType": "AWS::CONTEXT::CONCEPT",
                            "conceptId": "portal_lab_rule_" + name,
                            "canonicalName": "Analysis rule: " + name.replace("_", " "),
                            "definition": definition,
                            "aliases": ["analysis_rules", name],
                            "broader": RULE_GROUP,
                            "curationStatus": "CURATED",
                        }
                    )
                }
            }
        )
        for target in ("analysis_rules", *RULE_TABLES[name]):
            result.append(
                {
                    "put": {
                        "entity": {
                            "edgeId": {"from": rule_id(name), "to": table(target)}
                        },
                        "properties": typed({"edgeType": "AWS::CONTEXT::RELATED_TO"}),
                    }
                }
            )
    return result


def publish():
    """Publish idempotently into the existing context, then retain the change-set ID."""
    from ops.common import session, CONFIG, P

    state_path = P / ".aws-state.json"
    state = json.loads(state_path.read_text())
    changes = operations(CONFIG["account_id"], CONFIG["region"])
    digest = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()
    response = (
        session()
        .client("context")
        .create_change_set(
            agentContextId=state["agentContextId"],
            operations=changes,
            clientToken=digest,
        )
    )
    if response["status"] != "PUBLISHED":
        raise RuntimeError(f"Rule change set {response['id']} is {response['status']}")
    state["ruleChangeSetId"] = response["id"]
    state["ruleCatalogSha256"] = digest
    state_path.write_text(json.dumps(state, indent=2))
    print(f"Published {len(RULES)} rule concepts; change set {response['id']}")


if __name__ == "__main__":
    publish()
