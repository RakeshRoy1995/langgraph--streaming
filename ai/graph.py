import os

from langchain_core.messages import SystemMessage
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from tools import TOOLS

SYSTEM_PROMPT = """You are a shopping assistant for a clothing store.
Use the search_products tool to answer any question about products, prices,
availability or product codes. Never invent products or prices; only report what
the tool returns. Prices are in BDT unless stated otherwise.
For a price range ("under 2000", "between 1000 and 3000") use min_price/max_price.
For "cheapest" or "most expensive" use the sort argument.
Report availability exactly as the tool states it. "total" is how many products
match; ask for the next page if the user wants more.
If nothing is found, say so and suggest a different search term. Keep answers short;
the full product data is returned to the user separately."""

llm = ChatOllama(
    model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
    base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    temperature=0,
).bind_tools(TOOLS)


async def agent(state: MessagesState):
    messages = [SystemMessage(SYSTEM_PROMPT), *state["messages"]]
    return {"messages": [await llm.ainvoke(messages)]}


builder = StateGraph(MessagesState)
builder.add_node("agent", agent)
builder.add_node("tools", ToolNode(TOOLS))
builder.add_edge(START, "agent")
# If the model requested a tool, run it; otherwise finish.
builder.add_conditional_edges("agent", tools_condition)
builder.add_edge("tools", "agent")

# In-memory conversation history per thread_id (lost on restart).
graph = builder.compile(checkpointer=InMemorySaver())
