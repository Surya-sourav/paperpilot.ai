import json

from fastapi.testclient import TestClient


def test_api_and_agent_stream(store, sample_pdf):
    from paperpilot.server import app

    with TestClient(app) as client:
        assert client.get("/api/health").json()["offline"] is True
        r = client.post("/api/papers", files={"file": ("s.pdf", sample_pdf.read_bytes(), "application/pdf")})
        assert r.status_code == 200
        pid = r.json()["id"]
        assert client.get(f"/api/papers/{pid}").json()["references"]
        assert client.get(f"/api/papers/{pid}/pdf").content.startswith(b"%PDF")
        assert client.post("/api/papers", files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 400
        pdf = client.post("/api/notes/pdf", json={"title": "N", "markdown": "## A\n\n- b"})
        assert pdf.content.startswith(b"%PDF")

        body = {
            "threadId": pid, "runId": "r1", "state": {"paper_id": pid},
            "messages": [{"id": "m1", "role": "user", "content": "/summarize"}],
            "tools": [], "context": [], "forwardedProps": {},
        }
        with client.stream("POST", "/agent", json=body, headers={"accept": "text/event-stream"}) as resp:
            events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
        types = [e["type"] for e in events]
        assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED"
        snap = [e for e in events if e["type"] == "MESSAGES_SNAPSHOT"][-1]["messages"]
        assert any(tc["function"]["name"] == "show_artifact" for m in snap for tc in (m.get("toolCalls") or []))
        state = [e for e in events if e["type"] == "STATE_SNAPSHOT"][-1]["snapshot"]
        assert state["summary"]["tldr"]

        # History restore: the checkpointed thread comes back as AG-UI messages + artifacts.
        thread = client.get(f"/api/threads/{pid}").json()
        roles = [m["role"] for m in thread["messages"]]
        assert roles[0] == "user" and thread["messages"][0]["content"] == "/summarize"
        assert "assistant" in roles and "tool" in roles
        call = next(tc for m in thread["messages"] for tc in (m.get("toolCalls") or []))
        assert call["function"]["name"] == "show_artifact"
        assert thread["state"]["summary"]["tldr"] and thread["state"]["paper_id"] == pid
        assert client.get("/api/threads/unknown-thread").json()["messages"] == []
