from ops.common import session, CONFIG

"""Export only pre-entry research inputs and their reviewed meanings to Glue/S3."""
import sys, json, boto3, time
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

P = Path(__file__).resolve().parents[2]
from portal_lab.engine import PLAYERS, stats

DB = "portal_lab_context"
s = session()
account = s.client("sts").get_caller_identity()["Account"]
assert account == CONFIG["account_id"]
statepath = P / ".aws-state.json"
state = json.loads(statepath.read_text())
glue = s.client("glue")
iam = s.client("iam")
ctx = s.client("context")
bucket = state["bucket"]
catalog = f"arn:aws:glue:us-east-1:{account}:catalog"


def save():
    statepath.write_text(json.dumps(state, indent=2))


from ops.build.context_data import tables

try:
    glue.create_database(
        DatabaseInput={
            "Name": DB,
            "Description": "Portal Lab public pre-transfer research inputs, metric definitions and analysis rules. No draft outcomes or visitor conversations.",
        }
    )
except glue.exceptions.AlreadyExistsException:
    pass
for name, (description, rows, comments) in tables.items():
    table = pa.Table.from_pylist(rows)
    path = P / "dist" / f"{name}.parquet"
    pq.write_table(table, path)
    s.client("s3").upload_file(str(path), bucket, f"context/tables/{name}/data.parquet")
    columns = []
    for f in table.schema:
        typ = (
            "bigint"
            if pa.types.is_integer(f.type)
            else (
                "double"
                if pa.types.is_floating(f.type)
                else "boolean" if pa.types.is_boolean(f.type) else "string"
            )
        )
        columns.append(
            {
                "Name": f.name,
                "Type": typ,
                "Comment": comments.get(f.name, f.name.replace("_", " ")),
            }
        )
    t = {
        "Name": name,
        "Description": description,
        "TableType": "EXTERNAL_TABLE",
        "Parameters": {"classification": "parquet", "EXTERNAL": "TRUE"},
        "StorageDescriptor": {
            "Columns": columns,
            "Location": f"s3://{bucket}/context/tables/{name}/",
            "InputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
            "OutputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
            "SerdeInfo": {
                "SerializationLibrary": "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
            },
        },
    }
    try:
        glue.create_table(DatabaseName=DB, TableInput=t)
    except glue.exceptions.AlreadyExistsException:
        glue.update_table(DatabaseName=DB, TableInput=t)
    print(name, len(rows), flush=True)
role = "PortalLabContextIngestion"
trust = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "glue.amazonaws.com"},
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {"aws:SourceAccount": account},
                "ArnEquals": {"aws:SourceArn": catalog},
            },
        }
    ],
}
try:
    rolearn = iam.get_role(RoleName=role)["Role"]["Arn"]
except iam.exceptions.NoSuchEntityException:
    rolearn = iam.create_role(
        RoleName=role, AssumeRolePolicyDocument=json.dumps(trust)
    )["Role"]["Arn"]
    time.sleep(8)
iam.put_role_policy(
    RoleName=role,
    PolicyName="PortalLabContextIngestion",
    PolicyDocument=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "context:IngestAgentContext",
                    "Resource": f"arn:aws:context:us-east-1:{account}:agent-context/*",
                    "Condition": {
                        "ArnEquals": {"context:SourceArn": catalog},
                        "StringEquals": {"aws:ResourceAccount": account},
                    },
                },
                {"Effect": "Allow", "Action": "glue:SendMetadata", "Resource": catalog},
            ],
        }
    ),
)
prior = glue.get_catalog_discovery()["Mode"]
state.setdefault("priorCatalogDiscovery", prior)
save()
if prior != "OPTED_IN":
    print(
        "Enabling Glue metadata discovery prerequisite",
        glue.put_catalog_discovery(Mode="OPTED_IN"),
        flush=True,
    )
if "contextConnectionId" not in state:
    r = ctx.create_connection(
        name="portal-lab-research",
        dataSource={"type": "GLUE_DATA_CATALOG", "location": {"arn": catalog}},
        scope={
            "selectors": [
                {
                    "path": [
                        {"level": "glueCatalog", "id": catalog},
                        {"level": "glueDatabase", "id": DB},
                    ]
                }
            ]
        },
        ingestionConfig={"roleArn": rolearn},
        clientToken="portal-lab-context-connection-v1",
        tags={"Project": "PortalLab"},
    )
    state["contextConnectionId"] = r["id"]
    save()
    print("Connection", r["id"], r["status"], flush=True)
for _ in range(120):
    status = ctx.get_connection(connectionId=state["contextConnectionId"])["status"]
    if status == "ACTIVE":
        break
    if status not in ["CREATING", "UPDATING"]:
        raise RuntimeError("Context connection status: " + status)
    time.sleep(5)
else:
    raise TimeoutError("Context connection did not become ACTIVE")
if "agentContextId" not in state:
    r = ctx.create_agent_context(
        name="portal-lab-research",
        description="Public basketball pre-transfer data meanings, source schemas, definitions and reviewed cutoff rules.",
        connectionMappings=[
            {
                "connectionId": state["contextConnectionId"],
                "ontologyMappings": [
                    {"ontologyId": "arn:aws:context:us-east-1::ontology/data"}
                ],
            }
        ],
        clientToken="portal-lab-agent-context-v1",
        tags={"Project": "PortalLab"},
    )
    state.update(agentContextId=r["id"], agentContextArn=r["arn"])
    save()
    print("Context", r["id"], r["status"], flush=True)
resources = [
    catalog,
    f"arn:aws:glue:us-east-1:{account}:database/{DB}",
    f"arn:aws:glue:us-east-1:{account}:table/{DB}/*",
]
iam.put_role_policy(
    RoleName="PortalLabAgentCoreRuntime",
    PolicyName="PortalLabContextRead",
    PolicyDocument=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "context:SearchAgentContext",
                        "context:TraverseAgentContext",
                    ],
                    "Resource": state["agentContextArn"],
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "glue:GetCatalog",
                        "glue:GetDatabase",
                        "glue:GetTable",
                        "glue:GetTables",
                        "glue:GetPartitions",
                    ],
                    "Resource": resources,
                },
            ],
        }
    ),
)
(P / "data/context-catalog.json").write_text(
    json.dumps(
        {
            "database": DB,
            "tables": {
                k: {"description": v[0], "columns": v[2], "rows": len(v[1])}
                for k, v in tables.items()
            },
        },
        indent=2,
    )
)
print("Catalog published and scoped runtime permissions attached", flush=True)
