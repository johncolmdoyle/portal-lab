from ops.common import session, CONFIG

"""Publish reviewed Glue metadata into AWS Context; no automatic-inference claim."""
import boto3, json, hashlib
from pathlib import Path

P = Path(__file__).resolve().parents[2]
s = session()
state = json.loads((P / ".aws-state.json").read_text())
g = s.client("glue")
c = s.client("context")
account = s.client("sts").get_caller_identity()["Account"]
assert account == CONFIG["account_id"]
ops = []
ids = {}
columns = {}


def props(d):
    return {
        k: ({"stringListValue": v} if isinstance(v, list) else {"stringValue": v})
        for k, v in d.items()
    }


def edge(a, b, t, **kw):
    ops.append(
        {
            "put": {
                "entity": {"edgeId": {"from": a, "to": b}},
                "properties": props(
                    {"edgeType": "AWS::CONTEXT::" + t, "vendor": "GLUE", **kw}
                ),
            }
        }
    )


for t in g.get_tables(DatabaseName="portal_lab_context")["TableList"]:
    name = t["Name"]
    arn = f"arn:aws:glue:us-east-1:{account}:table/portal_lab_context/{name}"
    nid = "glueTable:" + arn
    ids[name] = nid
    ops.append(
        {
            "put": {
                "properties": props(
                    {
                        "nodeType": "AWS::CONTEXT::TABLE",
                        "vendor": "GLUE",
                        "name": name,
                        "tableArn": arn,
                        "catalogId": account,
                        "databaseName": "portal_lab_context",
                        "description": t["Description"]
                        + " Provenance: catalog metadata explicitly published by Portal Lab through AWS Context curation.",
                        "storageLocation": t["StorageDescriptor"]["Location"],
                        "curationStatus": "CURATED",
                    }
                )
            }
        }
    )
    for col in t["StorageDescriptor"]["Columns"]:
        cid = f"glueColumn:{nid}:{col['Name']}"
        columns[name, col["Name"]] = cid
        ops.append(
            {
                "put": {
                    "properties": props(
                        {
                            "nodeType": "AWS::CONTEXT::COLUMN",
                            "vendor": "GLUE",
                            "name": col["Name"],
                            "tableNodeId": nid,
                            "dataType": col["Type"],
                            "description": col.get("Comment", ""),
                            "curationStatus": "CURATED",
                        }
                    )
                }
            }
        )
        edge(nid, cid, "HAS_COLUMN")
for t in ["game_logs", "entry_metrics"]:
    edge(
        ids[t],
        ids["transfers"],
        "DECLARED_JOINS_TO",
        sourceJoinKeys=["player_id"],
        targetJoinKeys=["player_id"],
        joinType="INNER",
    )
for t in ["game_logs", "entry_metrics", "transfers"]:
    edge(ids["analysis_rules"], ids[t], "RELATED_TO")
edge(ids["metric_definitions"], ids["entry_metrics"], "RELATED_TO")
edge(ids["metric_definitions"], ids["game_logs"], "RELATED_TO")
for k in [
    "mpg",
    "efg",
    "ppg",
    "rebounds_per40",
    "assists_per40",
    "blocks_per40",
    "games",
    "minutes",
]:
    if ("entry_metrics", k) in columns:
        edge(
            columns["metric_definitions", k], columns["entry_metrics", k], "RELATED_TO"
        )
# Ontology substitutions are percent-encoded by AWS when building node IDs.
from urllib.parse import quote


def canonical(n):
    if n.startswith("glueTable:"):
        return "glueTable:" + quote(n[len("glueTable:") :], safe="")
    if n.startswith("glueColumn:"):
        table, name = n[len("glueColumn:") :].rsplit(":", 1)
        return "glueColumn:" + quote(table, safe="") + ":" + quote(name, safe="")
    return n


for op in ops:
    e = op["put"].get("entity", {}).get("edgeId")
    if e:
        e["from"] = canonical(e["from"])
        e["to"] = canonical(e["to"])
if (P / "data/context-curation.json").exists():
    ops = [op for op in ops if "entity" in op["put"]]
body = json.dumps(ops, sort_keys=True)
r = c.create_change_set(
    agentContextId=state["agentContextId"],
    operations=ops,
    clientToken=hashlib.sha256(body.encode()).hexdigest(),
)
print({k: v for k, v in r.items() if k != "ResponseMetadata"})
(P / "data/context-curation.json").write_text(
    json.dumps(
        {
            "changeSetId": r["id"],
            "status": r["status"],
            "operations": len(ops),
            "source": "Explicitly curated from live Glue catalog; relationships reviewed against engine.py",
        },
        indent=2,
    )
)

if r["status"] != "PUBLISHED":
    raise RuntimeError(
        "Context curation is "
        + r["status"]
        + "; inspect the change set before continuing."
    )

# Rule concepts are separate entities, linked to their catalog source tables.
from ops.infra.rule_entities import publish as publish_rules

publish_rules()
