"""Managed AWS integrations; callers supply identities only through the trusted proxy."""

import datetime, json, os, uuid, urllib.request
from contextlib import contextmanager
import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest


@contextmanager
def span(name, **attrs):
    """Create a named OpenTelemetry span when tracing is installed; otherwise behave as
    a no-op context manager.
    """
    try:
        from opentelemetry import trace
    except ImportError:
        yield None
        return
    with trace.get_tracer("portal-lab").start_as_current_span(
        name, attributes=attrs
    ) as s:
        yield s


def trace_id():
    """Return the active trace ID for the UI, or None when tracing is unavailable."""
    try:
        from opentelemetry import trace

        ctx = trace.get_current_span().get_span_context()
        return format(ctx.trace_id, "032x") if ctx.is_valid else None
    except ImportError:
        return None


def identity(payload):
    """Validate the trusted proxy's actor hash and conversation UUID before Memory
    access.
    """
    actor = payload.get("actor_id", "")
    session = payload.get("conversation_id", "")
    if len(actor) != 64 or any(c not in "0123456789abcdef" for c in actor):
        raise ValueError("Invalid conversation identity")
    return actor, str(uuid.UUID(session))


def history(payload):
    """Read all event pages for one actor/conversation, sort chronologically, and
    retain the latest eight exchanges from our saved turn blobs.
    """
    actor, session = identity(payload)
    with span(
        "memory.load",
        **{
            "gen_ai.operation.name": "memory",
            "aws.agentcore.memory.id": os.environ["AGENTCORE_MEMORY_ID"],
        }
    ):
        client = boto3.client("bedrock-agentcore")
        events = []
        token = None
        while True:
            r = client.list_events(
                memoryId=os.environ["AGENTCORE_MEMORY_ID"],
                actorId=actor,
                sessionId=session,
                includePayloads=True,
                maxResults=100,
                **({"nextToken": token} if token else {})
            )
            events += r.get("events", [])
            token = r.get("nextToken")
            if not token:
                break
        turns = []
        for e in sorted(events, key=lambda x: x["eventTimestamp"]):
            for item in e.get("payload", []):
                blob = item.get("blob")
                if isinstance(blob, str):
                    try:
                        blob = json.loads(blob)
                    except ValueError:
                        continue
                if isinstance(blob, dict):
                    turns += blob.get("turns", [])
        return turns[-16:]


def remember(payload, result):
    """Persist user/assistant text and structured UI evidence as one Memory event. The
    request UUID is the idempotency token for this write, not a guarantee of
    exactly-once model execution.
    """
    actor, session = identity(payload)
    user = {"role": "user", "text": payload["prompt"], "context": payload["context"]}
    assistant = {
        "role": "assistant",
        "text": result["answer"],
        "context": result.get("selection") or payload["context"],
        "tools": result.get("tools", []),
        "trace_id": result.get("trace_id"),
        "context_graph": result.get("context_graph"),
    }
    with span("memory.save", **{"gen_ai.operation.name": "memory"}):
        boto3.client("bedrock-agentcore").create_event(
            memoryId=os.environ["AGENTCORE_MEMORY_ID"],
            actorId=actor,
            sessionId=session,
            eventTimestamp=datetime.datetime.now(datetime.timezone.utc),
            clientToken=str(uuid.UUID(payload["request_id"])),
            payload=[
                {"conversational": {"content": {"text": user["text"]}, "role": "USER"}},
                {
                    "conversational": {
                        "content": {"text": assistant["text"]},
                        "role": "ASSISTANT",
                    }
                },
                {"blob": json.dumps({"turns": [user, assistant]})},
            ],
        )


def gateway(name, args):
    """Invoke an allowlisted analysis tool over MCP using temporary AWS credentials and
    SigV4. Carry trace headers and accept either JSON or a server-sent response.
    """
    with span(
        "execute_tool " + name,
        **{"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name}
    ):
        url = os.environ["AGENTCORE_GATEWAY_URL"]
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": str(uuid.uuid4()),
                "method": "tools/call",
                "params": {"name": "analysis___" + name, "arguments": args},
            }
        ).encode()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        try:
            from opentelemetry.propagate import inject

            inject(headers)
        except ImportError:
            pass
        request = AWSRequest(method="POST", url=url, data=body, headers=headers)
        SigV4Auth(
            boto3.Session().get_credentials().get_frozen_credentials(),
            "bedrock-agentcore",
            os.getenv("AWS_REGION", "us-east-1"),
        ).add_auth(request)
        with urllib.request.urlopen(
            urllib.request.Request(url, data=body, headers=dict(request.headers)),
            timeout=35,
        ) as r:
            raw = r.read().decode()
        if raw.startswith("event:") or raw.startswith("data:"):
            raw = next(
                line[5:].strip()
                for line in raw.splitlines()
                if line.startswith("data:")
            )
        response = json.loads(raw)
        if "error" in response:
            raise RuntimeError(
                "Gateway rejected the tool request: " + str(response["error"])
            )
        result = response["result"]
        if result.get("isError"):
            raise RuntimeError("Gateway tool failed: " + str(result.get("content")))
        if "structuredContent" in result:
            return result["structuredContent"]
        chunks = [
            c["text"] for c in result.get("content", []) if c.get("type") == "text"
        ]
        return json.loads("".join(chunks))
