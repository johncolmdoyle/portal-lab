"""Loopback-only UI proxy. Credentials stay server-side; all analysis invokes AgentCore."""

import json, os, uuid, urllib.request, urllib.error
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from portal_lab.engine import catalog, player

SESSION_ID = str(uuid.uuid4())
P = Path(__file__).resolve().parents[1]
app = FastAPI(docs_url=None, redoc_url=None)


class ToolCall(BaseModel):
    action: str = Field(max_length=30)
    args: dict = {}


class Question(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    context: dict
    history: list = Field(default_factory=list, max_length=16)


def invoke(payload):
    """Proxy to the local AgentCore process, or an explicitly configured remote
    Runtime, while keeping credentials server-side.
    """
    arn = os.getenv("AGENTCORE_RUNTIME_ARN")
    try:
        body = json.dumps(payload).encode()
        if arn:
            import boto3

            client = boto3.client(
                "bedrock-agentcore", region_name=os.getenv("AWS_REGION", "us-east-1")
            )
            r = client.invoke_agent_runtime(
                agentRuntimeArn=arn,
                runtimeSessionId=SESSION_ID,
                payload=body,
                contentType="application/json",
                accept="application/json",
            )
            data = json.loads(r["response"].read())
        else:
            req = urllib.request.Request(
                os.getenv("AGENTCORE_LOCAL_URL", "http://127.0.0.1:8080/invocations"),
                data=body,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=75) as r:
                data = json.load(r)
        if "error" in data:
            raise HTTPException(400, data["error"])
        return data
    except HTTPException:
        raise
    except (urllib.error.URLError, TimeoutError):
        raise HTTPException(
            503, "AgentCore runtime is unavailable. Start the runtime and retry."
        )
    except Exception as e:
        # Avoid exposing credentials, AWS account details or raw upstream responses.
        print("Runtime failure:", type(e).__name__, flush=True)
        raise HTTPException(
            502,
            "AgentCore request failed. Check the runtime log and AWS configuration.",
        )


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Restrict the development server to loopback hostnames and expected browser
    origins.
    """
    host = request.headers.get("host", "").split(":")[0]
    if host not in ["127.0.0.1", "localhost", "testserver"]:
        return __import__("fastapi").responses.JSONResponse(
            {"detail": "Local demo only"}, status_code=403
        )
    origin = request.headers.get("origin")
    if (
        request.method == "POST"
        and origin
        and origin not in ["http://127.0.0.1:8767", "http://localhost:8767"]
    ):
        return __import__("fastapi").responses.JSONResponse(
            {"detail": "Origin not allowed"}, status_code=403
        )
    return await call_next(request)


@app.get("/api/catalog")
def get_catalog():
    return catalog()


@app.get("/api/status")
def status():
    return {
        "transport": (
            "AWS AgentCore"
            if os.getenv("AGENTCORE_RUNTIME_ARN")
            else "AgentCore local runtime"
        ),
        "chat": "Bedrock" if os.getenv("BEDROCK_MODEL_ID") else "Guided tools",
        "cloud_configured": bool(os.getenv("AGENTCORE_RUNTIME_ARN")),
    }


@app.post("/api/tool")
def tool(body: ToolCall):
    if body.action not in ["overview", "snapshot", "similar", "explain"]:
        raise HTTPException(400, "Unknown analysis tool")
    return invoke(body.model_dump())


@app.post("/api/chat")
def chat(body: Question):
    return invoke({"action": "chat", **body.model_dump()})


@app.get("/api/outcome/{pid}")
def outcome(pid: str):
    try:
        p = player(pid)
    except ValueError:
        raise HTTPException(404, "Unknown player")
    return {
        "drafted": p["drafted"],
        "window": [p["cohort"], p["cohort"] + 1],
        "note": "Later outcome, explicitly revealed for retrospective research. Never a model input.",
    }


app.mount("/", StaticFiles(directory=P / "static", html=True), name="ui")
