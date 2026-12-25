"""Runs the app with the real OpenAI and Tavily clients against local stand-ins for both services.

This checks what the demo model cannot: the requests that really go over the wire, strict schemas, tool
calls through both OpenAI APIs, and recovery from server errors.
"""

import itertools
import json

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app import demo
from app.main import create_app

from .conftest import make_settings, wait_until_stopped

USAGE = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}


def check_strict(schema: dict) -> None:
    """OpenAI refuses a strict schema that breaks these rules."""
    if schema.get("type") == "object":
        assert schema["additionalProperties"] is False
        assert sorted(schema["required"]) == sorted(schema["properties"])
    assert "default" not in schema
    for value in schema.values():
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, dict):
                for part in [child, *(v for v in child.values() if isinstance(v, dict))]:
                    check_strict(part)


def fake_services(seen: dict) -> FastAPI:
    app = FastAPI()
    ids = itertools.count()

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        body = await request.json()
        seen["auth"] = request.headers["authorization"]
        seen["models"].add(body["model"])
        assert "temperature" not in body  # newer models refuse it
        if seen["failures"]:
            return JSONResponse({"error": {"message": "try later"}}, seen["failures"].pop())
        prompt = "\n".join(m["content"] for m in body["messages"] if isinstance(m.get("content"), str))
        message = {"role": "assistant", "content": None}
        if "response_format" in body:
            spec = body["response_format"]["json_schema"]
            assert spec["strict"] is True
            check_strict(spec["schema"])
            message["content"] = json.dumps(demo.structured_reply(spec["name"], prompt))
        elif body.get("tools"):
            history = [
                ToolMessage(m["content"], tool_call_id=m["tool_call_id"]) if m["role"] == "tool" else HumanMessage(m.get("content") or "")
                for m in body["messages"]
            ]  # fmt: skip
            step = demo.next_tool_step(history)
            message["content"] = step.text or None
            if step.tool_calls:
                message["tool_calls"] = [
                    {"id": f"call_{next(ids)}", "type": "function",
                     "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                    for c in step.tool_calls
                ]  # fmt: skip
        else:
            message["content"] = demo.draft(prompt)
        return {
            "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}], "usage": USAGE,
        }  # fmt: skip

    @app.post("/v1/responses")
    async def responses(request: Request):
        """LangChain switches to this API when a GPT-6 model is given tools."""
        body = await request.json()
        seen["responses_api"] += 1
        history = []
        for item in body["input"]:
            if item.get("type") == "function_call_output":
                history.append(ToolMessage(item["output"], tool_call_id=item["call_id"]))
            elif item.get("role") in ("user", "system", "developer"):
                content = item["content"]
                text = content if isinstance(content, str) else "".join(c["text"] for c in content)
                history.append(HumanMessage(text))
        assert {t["name"] for t in body["tools"]} == {"web_search", "read_page"}
        step: AIMessage = demo.next_tool_step(history)
        output = [
            {"type": "function_call", "id": f"fc_{next(ids)}", "call_id": f"call_{next(ids)}",
             "name": c["name"], "arguments": json.dumps(c["args"]), "status": "completed"}
            for c in step.tool_calls
        ] or [
            {"type": "message", "id": f"msg_{next(ids)}", "role": "assistant", "status": "completed",
             "content": [{"type": "output_text", "text": step.text, "annotations": []}]}
        ]  # fmt: skip
        return {
            "id": f"resp_{next(ids)}", "object": "response", "created_at": 0, "status": "completed",
            "model": body["model"], "output": output, "parallel_tool_calls": True, "tool_choice": "auto",
            "tools": body["tools"], "error": None, "incomplete_details": None, "instructions": None,
            "metadata": {}, "temperature": None, "top_p": None,
            "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                      "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}},
        }  # fmt: skip

    @app.post("/search")
    async def search(request: Request):
        body = await request.json()
        seen["tavily_access"] = (
            request.headers.get("x-tavily-access-mode") or request.headers["authorization"]
        )
        return {"query": body["query"], "results": await demo.DemoSearch().search(body["query"], "any")}

    @app.post("/extract")
    async def extract(request: Request):
        url = (await request.json())["urls"][0]
        return {
            "results": [{"url": url, "raw_content": await demo.DemoSearch().read(url)}],
            "failed_results": [],
        }

    return app


@pytest.mark.parametrize(
    ("model", "tavily_key", "access"),
    [("gpt-6-luna", "tvly-test", "Bearer tvly-test"), ("some-other-model", "", "keyless")],
)
def test_full_run_over_http(serve, model, tavily_key, access):
    seen = {"models": set(), "responses_api": 0, "failures": [500, 429]}
    address = serve(fake_services(seen))
    settings = make_settings(
        openai_api_key="sk-test", openai_base_url=f"{address}/v1", openai_model=model,
        openai_smart_model="gpt-6.1-terra", tavily_api_key=tavily_key, tavily_base_url=address,
    )  # fmt: skip
    with TestClient(create_app(settings)) as client:
        run_id = client.post("/api/runs", json={"topic": demo.DEMO_TOPIC, "depth": "standard"}).json()["id"]
        run = wait_until_stopped(client, run_id, timeout=60)
        client.delete(f"/api/runs/{run_id}")
    assert run["status"] == "done", run["error"]
    assert not seen["failures"]  # both errors were met, and retried
    assert run["review"]["approved"] and "1,200" not in run["report"]
    assert seen["auth"] == "Bearer sk-test" and seen["tavily_access"] == access
    assert seen["models"] == {model, "gpt-6.1-terra"}
    assert (seen["responses_api"] > 0) == model.startswith("gpt-6")
    assert run["usage"][model]["input_tokens"] > 0 and run["usage"]["gpt-6.1-terra"]["output_tokens"] > 0


def test_rejected_key_stops_the_run_with_advice(serve):
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def refuse():
        return JSONResponse({"error": {"message": "Incorrect API key", "code": "invalid_api_key"}}, 401)

    settings = make_settings(openai_api_key="sk-wrong", openai_base_url=f"{serve(app)}/v1")
    with TestClient(create_app(settings)) as client:
        run_id = client.post("/api/runs", json={"topic": "solar power"}).json()["id"]
        run = wait_until_stopped(client, run_id)
        client.delete(f"/api/runs/{run_id}")
    assert run["status"] == "failed" and "OPENAI_API_KEY" in run["error"]
