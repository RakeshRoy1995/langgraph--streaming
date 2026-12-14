import json
import os
import uuid

import httpx
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402

_PRODUCTS_API_URL = os.getenv("PRODUCTS_API_URL", "http://localhost:3000").rstrip("/")
_APP_CODE = os.getenv("APP_CODE", "ilyn-bd-app")
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from graph import graph  # noqa: E402

app = FastAPI(title="Commerce AI")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    thread_id: str | None = None


class ToolCallInfo(BaseModel):
    name: str
    args: dict


class ChatResponse(BaseModel):
    thread_id: str
    reply: str
    tool_calls: list[ToolCallInfo]
    # Full product JSON from every search made while answering this message
    # (the rows from the backend's /products endpoint). Empty if no search ran.
    products: list[dict]


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/products/{slug}")
async def product_detail(slug: str):
    """Proxy to the external products API, adding the required appcode header."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{_PRODUCTS_API_URL}/products/{slug}",
                headers={"appcode": _APP_CODE},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    thread_id = request.thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    state = await graph.ainvoke(
        {"messages": [HumanMessage(request.message)]},
        config=config,
    )

    # Collect the tool calls made while answering this message.
    new_messages = []
    for message in reversed(state["messages"]):
        if isinstance(message, HumanMessage):
            break
        new_messages.append(message)

    tool_calls = [
        ToolCallInfo(name=call["name"], args=call["args"])
        for message in reversed(new_messages)
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]

    # Full API results come from the tool artifacts (not shown to the model).
    products: list[dict] = []
    seen_ids: set = set()
    for message in reversed(new_messages):
        if isinstance(message, ToolMessage) and isinstance(message.artifact, dict):
            for product in message.artifact.get("results", []):
                if product["id"] not in seen_ids:
                    seen_ids.add(product["id"])
                    products.append(product)

    final = state["messages"][-1]
    reply = final.content if not isinstance(final, ToolMessage) else ""

    return ChatResponse(
        thread_id=thread_id,
        reply=reply,
        tool_calls=tool_calls,
        products=products,
    )


def _sse(event: str, data) -> str:
    """Format one Server-Sent Event."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    """Same as /chat, but streams the answer as Server-Sent Events.

    Events, in order:
      meta       {"thread_id"}            once, first
      tool_call  {"name", "args"}         when the model decides to search
      products   {"products": [...]}      full product rows from each search
      token      {"text"}                 pieces of the reply, as the model writes them
      done       {"reply"}                the full reply, last
      error      {"message"}              if something fails (then the stream ends)
    """
    thread_id = request.thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    async def events():
        yield _sse("meta", {"thread_id": thread_id})
        reply = ""
        try:
            # "messages" yields LLM tokens as they are generated;
            # "updates" yields each node's finished output (tool calls, tool results).
            async for mode, payload in graph.astream(
                {"messages": [HumanMessage(request.message)]},
                config=config,
                stream_mode=["messages", "updates"],
            ):
                if mode == "messages":
                    chunk, metadata = payload
                    if (
                        metadata.get("langgraph_node") == "agent"
                        and isinstance(chunk, AIMessageChunk)
                        and isinstance(chunk.content, str)
                        and chunk.content
                    ):
                        reply += chunk.content
                        yield _sse("token", {"text": chunk.content})

                elif mode == "updates":
                    for node, update in payload.items():
                        for message in (update or {}).get("messages", []):
                            if node == "agent" and isinstance(message, AIMessage):
                                for call in message.tool_calls:
                                    yield _sse("tool_call", {"name": call["name"], "args": call["args"]})
                                    # Text streamed before a tool call is not the final answer.
                                    reply = ""
                            elif (
                                node == "tools"
                                and isinstance(message, ToolMessage)
                                and isinstance(message.artifact, dict)
                            ):
                                yield _sse("products", {"products": message.artifact.get("results", [])})
        except Exception as error:  # report to the client instead of cutting the stream silently
            yield _sse("error", {"message": str(error)})
            return

        yield _sse("done", {"reply": reply})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    # Lets you start the server with `python server.py` (or VS Code's Run button).
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
