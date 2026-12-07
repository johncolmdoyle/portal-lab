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


RULES = {
    "strict_cutoff": "Include a game only when game_date < min(selected_date, reported portal-entry cutoff). Exclude the entire cutoff day. Never include future games.",
    "reported_dates": "Portal entry dates are public Verbal Commits reports, not official NCAA timestamps. Source URL is retained. Conflicts and ambiguous identity matches were excluded.",
    "retrospective_model": "Rankings use a fixed, retrospectively trained logistic model. The selected athlete and their other transfer appearances are excluded from its training fold. Rank is an ordinal within the transfer cohort, not a draft probability or a causal effect.",
    "score_change": "Ranking-change contributions are coefficient-weighted standardized input changes, in log-odds units. Their sum explains score change; rank also changes when peers change.",
    "similarity": "Same-cohort peers: >=5 games, >=3 shared inputs. Distance uses shared MPG, eFG%, prior-year team strength, HS height and log recruiting rank. Only shared dimensions contribute. Outcomes excluded.",
    "missing_inputs": "Model inputs missing at the cutoff use training-fold medians plus missing-data indicators. Similarity uses only jointly observed dimensions. Height and recruiting rank are high-school records, not current measurements.",
    "join_identity": "Join transfers, game logs and entry metrics on player_id, a player-cohort ID. athlete_id identifies repeated athletes across cohorts. Name search is application logic, not a graph-proven identity match.",
}
METRICS = {
    "games": "Count of positive-minute game records strictly before the cutoff.",
    "minutes": "Sum of minutes in included games, measured in minutes.",
    "mpg": "Minutes per game = total included minutes / included games.",
    "efg": "Effective field-goal percentage = 100 * (field goals made + 0.5 * three-pointers made) / field goals attempted.",
    "ppg": "Points per game = included points / included games.",
    "rebounds_per40": "Rebounds per 40 minutes = 40 * included rebounds / included minutes. NEVER rebounds per game (RPG).",
    "assists_per40": "Assists per 40 minutes = 40 * included assists / included minutes. NEVER assists per game (APG).",
    "blocks_per40": "Blocks per 40 minutes = 40 * included blocks / included minutes. NEVER blocks per game.",
}
tables = {}
transfers = [
    {
        k: p[k]
        for k in [
            "id",
            "athlete_id",
            "name",
            "origin",
            "cohort",
            "entry",
            "cutoff",
            "source",
            "height",
            "recruit_rank",
            "rating",
        ]
    }
    for p in PLAYERS.values()
]
for p in transfers:
    p["player_id"] = p.pop("id")
tables["transfers"] = (
    "One record per player-cohort transfer. Public Verbal Commits entry-date records matched to ESPN/sportsdataverse games. JOIN on player_id. No later draft outcomes.",
    transfers,
    {
        "player_id": RULES["join_identity"],
        "entry": RULES["reported_dates"],
        "cutoff": RULES["strict_cutoff"],
        "source": "Verbal Commits player source URL.",
        "height": "High-school height in inches; missing values remain null.",
        "recruit_rank": "High-school recruiting rank; missing values remain null.",
        "rating": "Prior-year team rating from CollegeBasketballData; fixed across cutoff dates.",
    },
)
games = []
for p in PLAYERS.values():
    for g in p["games"]:
        games.append(
            {
                "player_id": p["id"],
                "game_id": g["id"],
                "game_date": g["date"],
                "opponent": g["opponent"],
                **dict(
                    zip(
                        [
                            "minutes",
                            "points",
                            "field_goals_made",
                            "field_goals_attempted",
                            "three_pointers_made",
                            "rebounds",
                            "assists",
                            "steals",
                            "blocks",
                            "turnovers",
                        ],
                        g["values"],
                    )
                ),
            }
        )
tables["game_logs"] = (
    "ESPN / sportsdataverse matched player-game box scores. Grain: player_id + game_id. Game records on or after entry excluded from bundle; selected-date queries must additionally apply strict_cutoff.",
    games,
    {
        "player_id": RULES["join_identity"],
        "game_date": RULES["strict_cutoff"],
        "minutes": "Minutes played in this game. Aggregate to minutes or MPG using metric definitions.",
        "assists": "Count of assists in this game. Aggregate per 40 minutes using assists_per40; do not relabel it APG.",
    },
)
metrics = []
for p in PLAYERS.values():
    row = stats(p, p["cutoff"])
    row.pop("units")
    metrics.append({"player_id": p["id"], **row})
tables["entry_metrics"] = (
    "Precomputed statistics at reported portal entry, derived from game_logs. These are entry-date totals only; earlier user-selected dates require recalculation by the analysis tools.",
    metrics,
    {**METRICS, "cutoff": RULES["strict_cutoff"], "player_id": RULES["join_identity"]},
)
tables["analysis_rules"] = (
    "Reviewed Portal Lab analysis rules. Each column description is the rule text; each value contains the same reviewed rule. These govern interpretation of the research data.",
    [RULES],
    RULES,
)
tables["metric_definitions"] = (
    "Reviewed metric definitions and units. Each column describes one derived statistic, with the same definition stored as its value. Apply to game_logs and entry_metrics.",
    [METRICS],
    METRICS,
)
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
