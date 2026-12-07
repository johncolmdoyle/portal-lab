"""Analysis functions invoked only by the AgentCore Gateway execution role."""

from portal_lab.engine import dispatch, PLAYERS, public


def handler(event, context):
    """Use the Gateway-provided tool name, never a browser-selected handler. Search
    exposes only public fields; numeric operations use the deterministic engine.
    """
    name = context.client_context.custom["bedrockAgentCoreToolName"].split("___")[-1]
    if name == "search_players":
        q = event.get("query", "")
        cohort = event.get("cohort")
        if not isinstance(q, str) or not 1 <= len(q.strip()) <= 100:
            raise ValueError("Provide a player name")
        rows = [
            public(p)
            for p in PLAYERS.values()
            if q.casefold().strip() in p["name"].casefold()
            and (cohort is None or p["cohort"] == cohort)
        ]
        return {
            "matches": rows[:12],
            "total": len(rows),
            "note": "Use exact player IDs and cohorts; clarify ambiguous matches.",
        }
    if name not in ["overview", "snapshot", "similar", "explain"]:
        raise ValueError("Unknown tool")
    return dispatch(name, event)
