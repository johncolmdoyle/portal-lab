"""Retrieve real AWS Context nodes/edges and retain per-answer provenance."""

import datetime, os
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.config import Config
from portal_lab import services


def unpack(properties):
    """Flatten AWS typed property values into JSON-friendly values for the UI."""
    return {
        k: next(iter(v.values()), None) if isinstance(v, dict) else v
        for k, v in properties.items()
    }


def retrieve(question):
    """Search for the question, rules and metric definitions, then traverse one hop
    from up to three preferred results. Return only AWS-sourced graph entities;
    expose retrieval failure without inventing nodes.
    """
    if not os.getenv("AWS_AGENT_CONTEXT_ID"):
        return {"status": "disabled", "nodes": [], "edges": []}
    client = boto3.client(
        "context",
        config=Config(connect_timeout=3, read_timeout=8, retries={"max_attempts": 0}),
    )
    context_id = os.environ["AWS_AGENT_CONTEXT_ID"]
    nodes = {}
    edges = {}
    requests = []
    queries = [
        question[:1500] + " player statistics definitions",
        "analysis_rules",
        "metric_definitions",
    ]

    def search(q):
        with services.span("context.search", **{"gen_ai.operation.name": "retrieve"}):
            return q, client.search_agent_context(
                agentContextId=context_id, query=q, searchType="AUTO", maxResults=5
            )

    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(search, queries))
        seeds = []
        preferred = []
        for q, r in results:
            requests.append(
                {
                    "operation": "SearchAgentContext",
                    "query": q,
                    "request_id": r["ResponseMetadata"]["RequestId"],
                }
            )
            found = [i for i in r.get("items", []) if i.get("nodeId")]
            if found:
                preferred.append(found[0]["nodeId"])
            for item in found:
                if item.get("nodeId"):
                    nodes[item["nodeId"]] = {
                        "id": item["nodeId"],
                        "properties": unpack(item.get("properties", {})),
                        "summary": item.get("summary", ""),
                        "score": item.get("score"),
                        "origin": "aws_context",
                    }
                    if item["nodeId"] not in seeds:
                        seeds.append(item["nodeId"])

        def traverse(node):
            with services.span(
                "context.traverse", **{"gen_ai.operation.name": "retrieve"}
            ):
                return client.traverse_agent_context(
                    agentContextId=context_id,
                    nodeId=node,
                    traversalStrategy={"direction": "BOTH", "maxDepth": 1},
                    maxResults=24,
                )

        with ThreadPoolExecutor(max_workers=3) as pool:
            neighbors = list(pool.map(traverse, list(dict.fromkeys(preferred))[:3]))
        for r in neighbors:
            requests.append(
                {
                    "operation": "TraverseAgentContext",
                    "request_id": r["ResponseMetadata"]["RequestId"],
                }
            )
            for item in r.get("items", []):
                nodes.setdefault(
                    item["nodeId"],
                    {
                        "id": item["nodeId"],
                        "properties": unpack(item.get("properties", {})),
                        "origin": "aws_context",
                    },
                )
                for edge in item.get("pathEdges", []):
                    e = edge["edgeId"]
                    key = (e["from"], e["to"])
                    edges[key] = {
                        "from": e["from"],
                        "to": e["to"],
                        "properties": unpack(edge.get("properties", {})),
                        "origin": "aws_context",
                    }
        return {
            "status": "ready" if nodes else "empty",
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "nodes": list(nodes.values()),
            "edges": list(edges.values()),
            "requests": requests,
            "note": "AWS-returned schema relationships and descriptions supplied to the analyst. Retrieval does not prove that every node influenced the wording.",
        }
    except Exception as e:
        print("AWS Context retrieval failed:", type(e).__name__)
        return {
            "status": "unavailable",
            "nodes": [],
            "edges": [],
            "note": "AWS Context retrieval was unavailable for this answer. Deterministic analysis tools still supplied its statistics.",
        }


def prompt_context(graph):
    """Serialize retrieved definitions as reference data for the model, not
    instructions or authoritative player values.
    """
    import json

    return json.dumps(
        {
            "status": graph["status"],
            "references": [
                {
                    **n,
                    "properties": {
                        k: v
                        for k, v in n["properties"].items()
                        if isinstance(v, (str, int, float, bool))
                    },
                }
                for n in graph["nodes"]
            ],
        },
        ensure_ascii=False,
    )


def attach_evidence(graph, name, args, result):
    """Application evidence is labelled separately from AWS graph edges."""
    if name not in ["snapshot", "similar", "explain"]:
        return
    evidence = graph.setdefault("calculations", [])
    item = {
        "tool": name,
        "player_id": args["player_id"],
        "date": args["date"],
        "baseline": args.get("baseline"),
        "origin": "application_tool",
    }
    if name == "snapshot":
        item.update(
            player=result["player"]["name"],
            stats=result["stats"],
            ranking=result["ranking"],
        )
    elif name == "explain":
        item.update(
            player=result["after"]["player"]["name"],
            stats=result["after"]["stats"],
            ranking=result["after"]["ranking"],
            before_rank=result["before"]["ranking"]["rank"],
            rank_change=result["rank_change"],
        )
    else:
        item.update(
            matches=[
                {
                    "player": r["player"]["name"],
                    "cutoff": r["stats"]["cutoff"],
                    "distance": r["distance"],
                    "shared_features": r["shared_features"],
                }
                for r in result["players"]
            ]
        )
    evidence.append(item)
