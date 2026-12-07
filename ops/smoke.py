"""Exercise the public HTTPS path, real tools and live Bedrock response."""

import hashlib, json, urllib.request, urllib.error, http.cookiejar, uuid

SESSION = str(uuid.uuid4())
opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
import os

BASE = os.environ["PORTAL_URL"]


def request(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "Origin": BASE, "X-Portal-Test": "1"}
    if data:
        headers["x-amz-content-sha256"] = hashlib.sha256(data).hexdigest()
    with opener.open(
        urllib.request.Request(BASE + path, data=data, headers=headers), timeout=75
    ) as r:
        return json.load(r)


print("Status:", request("/api/status"))
assert len(request("/api/catalog")["players"]) == 2529
ctx = {"player_id": "2024-7326", "date": "2024-04-10", "baseline": "2024-01-01"}
r = request("/api/tool", {"action": "overview", "args": ctx})["result"]
assert r["snapshot"]["stats"]["minutes"] == 975
assert r["snapshot"]["ranking"]["rank"] == 49
assert r["explanation"]["before"]["ranking"]["rank"] == 112
assert len(r["similar"]["players"]) == 5
assert "drafted" not in json.dumps(r)
print("Overview: 975 minutes, rank 49, prior rank 112, 5 comparable players")
r = request(
    "/api/chat",
    {
        "prompt": "Who are two comparable players, and what should I be cautious about when interpreting this comparison?",
        "context": ctx,
        "conversation_id": SESSION,
        "request_id": str(uuid.uuid4()),
    },
)
assert r["mode"] == "bedrock" and "similar" in r["tools"]
assert r["context_graph"]["status"] == "ready" and r["context_graph"]["edges"]
print("Live analyst: Bedrock + Gateway + populated Context graph")
assert len(request("/api/conversation?session_id=" + SESSION)["messages"]) == 2
print("Managed conversation restored")
try:
    request(
        "/api/tool",
        {"action": "snapshot", "args": {"player_id": "bad", "date": "2024-01-01"}},
    )
    raise AssertionError("Invalid player accepted")
except urllib.error.HTTPError as e:
    assert e.code == 400
    print("Invalid player rejected")
print("HTTPS smoke checks passed")
