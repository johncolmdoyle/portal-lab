"""CloudFront-authenticated Lambda proxy. No AWS credentials are sent to browsers."""

import base64, datetime, hashlib, json, os, uuid, secrets, re
from http.cookies import SimpleCookie
from pathlib import Path
import boto3
from botocore.config import Config
from portal_lab.analytics import record

P = (
    Path(__file__).parent
    if (Path(__file__).parent / "catalog.json").exists()
    else Path(__file__).resolve().parents[1] / "dist/api"
)
CATALOG = json.loads((P / "catalog.json").read_text())
BY_ID = {p["id"]: p for p in CATALOG["players"]}
OUTCOMES = json.loads((P / "outcomes.json").read_text())
RUNTIME_VERSION = (
    json.loads((P / "runtime-version.json").read_text())["version"]
    if (P / "runtime-version.json").exists()
    else "local"
)
SESSION = str(uuid.uuid4())
client = boto3.client(
    "bedrock-agentcore",
    config=Config(connect_timeout=5, read_timeout=50, retries={"max_attempts": 0}),
)
ddb = boto3.client("dynamodb")
DOMAIN = os.getenv("PORTAL_ORIGIN", "http://127.0.0.1:8767")


def reply(status, body):
    """Build a non-cacheable JSON response in Lambda Function URL format."""
    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json; charset=utf-8",
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
        },
        "body": json.dumps(body, allow_nan=False),
    }


def validate_context(c):
    """Reject unknown player/cohort IDs and malformed calendar dates. The engine
    enforces the portal-entry cutoff.
    """
    if not isinstance(c, dict) or c.get("player_id") not in BY_ID:
        raise ValueError("Select a known player and cohort.")
    for k in ["date", "baseline"]:
        if k in c:
            datetime.date.fromisoformat(c[k])
    return c


def daily_budget():
    """Atomically reserve one chat request for the UTC day. Conditional writes keep
    concurrent Lambda invocations from exceeding the cap; this counts attempts, not
    successful answers.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    day = now.strftime("%Y-%m-%d")
    expiry = int((now + datetime.timedelta(days=3)).timestamp())
    try:
        ddb.update_item(
            TableName=os.environ["BUDGET_TABLE"],
            Key={"pk": {"S": "chat#" + day}},
            UpdateExpression="SET expires = :ttl ADD #n :one",
            ConditionExpression="attribute_not_exists(#n) OR #n < :limit",
            ExpressionAttributeNames={"#n": "requests"},
            ExpressionAttributeValues={
                ":ttl": {"N": str(expiry)},
                ":one": {"N": "1"},
                ":limit": {"N": os.getenv("CHAT_DAILY_LIMIT", "200")},
            },
        )
        return True
    except ddb.exceptions.ConditionalCheckFailedException:
        return False


def browser_identity(event):
    """Reuse or issue a random browser cookie and derive its Memory actor ID. The raw
    token stays in an HttpOnly cookie; clients cannot choose actor IDs in the JSON
    body.
    """
    cookies = SimpleCookie()
    try:
        cookies.load(
            "; ".join(event.get("cookies", []))
            or event.get("headers", {}).get("cookie", "")
        )
    except Exception:
        pass
    token = cookies.get("portal_identity")
    token = token.value if token else ""
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        token = secrets.token_hex(32)
    return (
        hashlib.sha256(token.encode()).hexdigest(),
        f"portal_identity={token}; Path=/; Max-Age=2592000; Secure; HttpOnly; SameSite=Strict",
    )


def invoke(payload):
    """Call the configured Runtime with a stable session scoped to actor, conversation
    and runtime version. A release gets a new execution session while Memory history
    remains attached to actor/conversation.
    """
    session = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            payload.get("actor_id", "public")
            + "/"
            + payload.get("conversation_id", SESSION)
            + "/"
            + RUNTIME_VERSION,
        )
    )
    trace = secrets.token_hex(16)
    r = client.invoke_agent_runtime(
        agentRuntimeArn=os.environ["AGENTCORE_RUNTIME_ARN"],
        runtimeSessionId=session,
        traceParent="00-" + trace + "-" + secrets.token_hex(8) + "-01",
        payload=json.dumps(payload).encode(),
        contentType="application/json",
        accept="application/json",
    )
    data = json.loads(r["response"].read())
    if "error" in data:
        return reply(400, {"detail": data["error"]})
    return reply(200, data)


def handler(event, context):
    """AWS entry point: attach identity and usage accounting around API routing.
    Attempts, answers and failures are distinct metrics; the analytics adapter fails
    open.
    """
    actor, cookie = browser_identity(event)
    is_chat = (
        event.get("rawPath") == "/api/chat"
        and event.get("requestContext", {}).get("http", {}).get("method") == "POST"
    )
    if is_chat:
        record(actor, "analyst_requests", event)
    result = handle(event, context, actor)
    if is_chat:
        record(
            actor,
            (
                "analyst_answers"
                if result["statusCode"] == 200
                and json.loads(result["body"]).get("answer")
                else "analyst_failures"
            ),
            event,
        )
    result["cookies"] = [cookie]
    return result


def handle(event, context, actor):
    """Route validated browser requests. Rebuild trusted Runtime payloads explicitly
    instead of forwarding browser-supplied identity or conversation history.
    """
    try:
        method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
        path = event.get("rawPath", "/")
        headers = {k.lower(): v for k, v in event.get("headers", {}).items()}
        if method == "POST" and headers.get("origin") and headers["origin"] != DOMAIN:
            return reply(403, {"detail": "Origin not allowed"})
        if method == "GET":
            if path == "/api/conversation":
                session = str(
                    uuid.UUID(
                        event.get("queryStringParameters", {}).get("session_id", "")
                    )
                )
                return invoke(
                    {
                        "action": "memory_history",
                        "actor_id": actor,
                        "conversation_id": session,
                    }
                )
            if path == "/api/catalog":
                return reply(200, CATALOG)
            if path == "/api/status":
                return reply(
                    200,
                    {
                        "transport": "AWS AgentCore · us-east-1",
                        "chat": "Bedrock Nova 2 Lite",
                        "cloud_configured": True,
                        "managed_memory": True,
                        "services": [
                            "Memory",
                            "Gateway",
                            "Observability",
                            "AWS Context",
                        ],
                    },
                )
            if path.startswith("/api/outcome/"):
                pid = path.removeprefix("/api/outcome/")
                if pid not in OUTCOMES:
                    return reply(404, {"detail": "Unknown player"})
                return reply(200, OUTCOMES[pid])
            return reply(404, {"detail": "Unknown endpoint"})
        if method != "POST" or path not in ["/api/tool", "/api/chat", "/api/analytics"]:
            return reply(405, {"detail": "Method not supported"})
        raw = event.get("body") or ""
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode()
        if len(raw.encode()) > 120000:
            return reply(413, {"detail": "Request too large"})
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object")
        if path == "/api/analytics":
            if payload.get("event") not in ["page_views", "context_maps"]:
                raise ValueError("Unknown event")
            record(actor, payload["event"], event)
            return reply(200, {"ok": True})
        if path == "/api/chat":
            prompt = payload.get("prompt")
            validate_context(payload.get("context"))
            if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000:
                raise ValueError("Question must contain 1–2000 characters")
            if not daily_budget():
                return reply(
                    429,
                    {
                        "detail": "The demo’s daily analyst limit has been reached. Try again tomorrow."
                    },
                )
            payload = {
                "action": "chat",
                "prompt": prompt,
                "context": payload["context"],
                "actor_id": actor,
                "conversation_id": str(uuid.UUID(payload.get("conversation_id", ""))),
                "request_id": str(uuid.UUID(payload.get("request_id", ""))),
            }
        else:
            if payload.get("action") not in [
                "overview",
                "snapshot",
                "similar",
                "explain",
            ]:
                raise ValueError("Unknown analysis tool")
            args = validate_context(payload.get("args"))
            if (
                payload["action"] in ["snapshot", "similar", "explain"]
                and "date" not in args
            ):
                raise ValueError("A cutoff date is required")
            if payload["action"] == "explain" and "baseline" not in args:
                raise ValueError("A comparison date is required")
            payload = {"action": payload["action"], "args": args}
        return invoke(payload)
    except (ValueError, TypeError, KeyError):
        return reply(
            400, {"detail": "Invalid request. Check the player, dates and question."}
        )
    except Exception as e:
        print(
            json.dumps(
                {
                    "error_type": type(e).__name__,
                    "request_id": getattr(context, "aws_request_id", None),
                }
            )
        )
        return reply(
            502,
            {
                "detail": "The analyst service could not complete this request. Please retry."
            },
        )
