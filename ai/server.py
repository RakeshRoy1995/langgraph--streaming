import uuid

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402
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


if __name__ == "__main__":
    # Lets you start the server with `python server.py` (or VS Code's Run button).
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
