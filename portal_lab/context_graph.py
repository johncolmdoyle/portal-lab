"""Retrieve real AWS Context nodes/edges and retain per-answer provenance."""

import datetime, os
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.config import Config
from portal_lab import services
from portal_lab.rules import RULES, rule_id


def unpack(properties):
    """Flatten AWS typed property values into JSON-friendly values for the UI."""
    return {
        k: next(iter(v.values()), None) if isinstance(v, dict) else v
        for k, v in properties.items()
    }


def retrieve(question):
    """Keep every retrieval route, distinguishing question searches from fixed lookups.

    Scores belong to individual search calls. Traversal has paths, not relevance
    scores. Bounds intentionally avoid loading the complete catalog on every turn.
    """
    if not os.getenv("AWS_AGENT_CONTEXT_ID"):
        return {"status": "disabled", "nodes": [], "edges": []}
    client = boto3.client(
        "context",
        config=Config(connect_timeout=3, read_timeout=8, retries={"max_attempts": 0}),
    )
    context_id = os.environ["AWS_AGENT_CONTEXT_ID"]
    nodes, edges, requests = {}, {}, []
    queries = [
        {
            "purpose": "question_rules",
            "query": question[:1500],
            "searchType": "SEMANTIC",
            "maxResults": 3,
            "filter": {
                "equalTo": {
                    "key": "nodeType",
                    "value": {"stringValue": "AWS::CONTEXT::CONCEPT"},
                }
            },
        },
        {
            "purpose": "question",
            "query": question[:1500] + " player statistics definitions",
            "searchType": "AUTO",
            "maxResults": 5,
        },
        {
            "purpose": "rules_lookup",
            "query": "analysis_rules",
            "searchType": "AUTO",
            "maxResults": 5,
        },
        {
            "purpose": "definitions_lookup",
            "query": "metric_definitions",
            "searchType": "AUTO",
            "maxResults": 5,
        },
    ]

    def search(spec):
        with services.span("context.search", **{"gen_ai.operation.name": "retrieve"}):
            return spec, client.search_agent_context(
                agentContextId=context_id,
                **{k: v for k, v in spec.items() if k != "purpose"}
            )

    def merge(item):
        node = nodes.setdefault(
            item["nodeId"],
            {
                "id": item["nodeId"],
                "properties": {},
                "origin": "aws_context",
                "retrievals": [],
            },
        )
        node["properties"].update(unpack(item.get("properties", {})))
        if item.get("summary"):
            node["summary"] = item["summary"]
        return node

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(search, queries))
        preferred = []
        for spec, response in results:
            request_id = response["ResponseMetadata"]["RequestId"]
            found = [item for item in response.get("items", []) if item.get("nodeId")]
            requests.append(
                {
                    "operation": "SearchAgentContext",
                    "request_id": request_id,
                    **spec,
                    "returned": len(found),
                    "has_more": bool(response.get("nextToken")),
                }
            )
            if found and found[0]["nodeId"] not in preferred:
                preferred.append(found[0]["nodeId"])
            for rank, item in enumerate(found, 1):
                merge(item)["retrievals"].append(
                    {
                        "kind": "search",
                        "purpose": spec["purpose"],
                        "query": spec["query"],
                        "search_type": spec["searchType"],
                        "score": item.get("score"),
                        "rank": rank,
                        "request_id": request_id,
                    }
                )

        def traverse(seed):
            with services.span(
                "context.traverse", **{"gen_ai.operation.name": "retrieve"}
            ):
                return seed, client.traverse_agent_context(
                    agentContextId=context_id,
                    nodeId=seed,
                    traversalStrategy={"direction": "BOTH", "maxDepth": 1},
                    maxResults=24,
                )

        with ThreadPoolExecutor(max_workers=4) as pool:
            neighbors = list(pool.map(traverse, preferred[:4]))
        for seed, response in neighbors:
            request_id = response["ResponseMetadata"]["RequestId"]
            requests.append(
                {
                    "operation": "TraverseAgentContext",
                    "request_id": request_id,
                    "seed_id": seed,
                    "direction": "BOTH",
                    "max_depth": 1,
                    "maxResults": 24,
                    "returned": len(response.get("items", [])),
                    "has_more": bool(response.get("nextToken")),
                }
            )
            for item in response.get("items", []):
                path = []
                for edge in item.get("pathEdges", []):
                    endpoints = edge["edgeId"]
                    record = {
                        "from": endpoints["from"],
                        "to": endpoints["to"],
                        "properties": unpack(edge.get("properties", {})),
                        "origin": "aws_context",
                    }
                    path.append(record)
                    edges[(record["from"], record["to"])] = record
                merge(item)["retrievals"].append(
                    {
                        "kind": "relationship",
                        "seed_id": seed,
                        "depth": item.get("depth"),
                        "direction": "BOTH",
                        "path": path,
                        "request_id": request_id,
                    }
                )
        return {
            "status": "ready" if nodes else "empty",
            "provenance_version": 2,
            "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "nodes": list(nodes.values()),
            "edges": list(edges.values()),
            "requests": requests,
            "rule_catalog": [{"id": rule_id(name), "name": name} for name in RULES],
            "note": "Search scores describe individual retrieval calls, not confidence or causal influence on an answer. Fixed catalog lookups are separate from question matches; traversal paths are AWS-returned.",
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
                    "id": n["id"],
                    "summary": n.get("summary", ""),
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
