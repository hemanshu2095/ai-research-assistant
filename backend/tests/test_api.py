import json

from fastapi.testclient import TestClient

from app import demo
from app.main import create_app

from .conftest import make_settings, wait_until_stopped


def read_events(client: TestClient, run_id: str, last: int = 0) -> list[dict]:
    text = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(last)}).text
    assert text.endswith("event: end\ndata: {}\n\n")
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][:-1]


def test_a_run_from_start_to_download(client):
    setup = client.get("/api/status").json()
    assert setup["ready"] and setup["demo"] and setup["demo_topic"] == demo.DEMO_TOPIC

    created = client.post("/api/runs", json={"topic": "anything at all", "depth": "standard"})
    assert created.status_code == 201
    run_id = created.json()["id"]

    # Following live ends by itself when the run ends, and every event arrives once and in order.
    events = read_events(client, run_id)
    ids = [e["id"] for e in events]
    assert ids == sorted(set(ids)) and events[-1]["message"] == "Report ready"
    assert {"planner", "research", "analysis", "fact_checker", "writer", "reviewer"} <= {
        e["agent"] for e in events
    }

    # Reconnecting continues after the last event seen.
    assert [e["id"] for e in read_events(client, run_id, last=ids[4])] == ids[5:]

    run = wait_until_stopped(client, run_id)
    assert run["status"] == "done" and run["topic"] == demo.DEMO_TOPIC and run["demo"]
    assert any(s["read"] for s in run["sources"])

    download = client.get(f"/api/runs/{run_id}/report.md")
    assert "how-ai-agents-plan" in download.headers["content-disposition"]
    assert (
        "demo mode" in download.text and "## Notes\n\n1. [" in download.text and "#note-" not in download.text
    )

    assert [r["id"] for r in client.get("/api/runs").json()] == [run_id]
    assert client.post(f"/api/runs/{run_id}/resume").status_code == 409
    assert client.delete(f"/api/runs/{run_id}").status_code == 204
    assert client.get(f"/api/runs/{run_id}").status_code == 404


def test_stop_then_resume(client, monkeypatch):
    monkeypatch.setattr(demo, "DELAY", 0.15)
    run_id = client.post("/api/runs", json={"topic": "agents", "depth": "quick"}).json()["id"]
    while not client.get(f"/api/runs/{run_id}").json()["plan"]:
        pass
    client.post(f"/api/runs/{run_id}/cancel")
    stopped = client.get(f"/api/runs/{run_id}").json()
    assert stopped["status"] == "cancelled" and not stopped["report"]

    assert client.post(f"/api/runs/{run_id}/resume").status_code == 202
    assert wait_until_stopped(client, run_id)["status"] == "done"
    messages = [e["message"] for e in read_events(client, run_id)]
    assert "Carrying on from the last saved step" in messages
    assert messages.count("Breaking the topic into questions") == 1  # planning was not repeated


def test_a_restart_marks_unfinished_runs_as_resumable(client, monkeypatch):
    monkeypatch.setattr(demo, "DELAY", 0.2)
    run_id = client.post("/api/runs", json={"topic": "agents", "depth": "quick"}).json()["id"]
    client.__exit__(None, None, None)  # the server stops in the middle of the run
    client.__enter__()
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "interrupted"
    client.post(f"/api/runs/{run_id}/resume")
    assert wait_until_stopped(client, run_id)["status"] == "done"


def test_bad_input_is_refused(client):
    assert client.post("/api/runs", json={"topic": "  a "}).status_code == 422
    assert client.post("/api/runs", json={"topic": "x" * 501}).status_code == 422
    assert client.post("/api/runs", json={"topic": "fine", "depth": "endless"}).status_code == 422
    assert client.get("/api/runs/not-an-id").status_code == 422
    assert client.get("/api/runs/00000000-0000-0000-0000-000000000000").status_code == 404


def test_without_a_key_the_app_starts_and_says_what_is_missing():
    with TestClient(create_app(make_settings())) as client:
        assert client.get("/api/status").json()["ready"] is False
        refused = client.post("/api/runs", json={"topic": "solar power"})
        assert refused.status_code == 409 and "OPENAI_API_KEY" in refused.json()["detail"]


def test_status_never_reveals_keys():
    settings = make_settings(openai_api_key="sk-secret", tavily_api_key="tvly-secret")
    with TestClient(create_app(settings)) as client:
        assert "secret" not in client.get("/api/status").text
