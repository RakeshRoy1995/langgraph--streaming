# 🛍️ Streaming AI Shopping Assistant

A full-stack AI shopping assistant powered by a **local LLM** (Ollama), **LangGraph** agent tooling, and a **React** frontend — with real-time streaming replies via Server-Sent Events.

No OpenAI key. No cloud AI costs. Runs entirely on your machine.

---

## ✨ Features

- 🔍 **Natural language product search** — ask in plain English: *"show me panjabi under 2000 taka"*, *"cheapest polo shirts"*, *"most expensive items"*
- ⚡ **Real-time streaming** — the reply appears word-by-word as the model writes it
- 🛒 **Product cards** — images, price, discount, and availability rendered alongside the reply
- 🔎 **Product detail modal** — click any card to see the full product: image gallery, description, specifications, materials and care instructions
- 💬 **Conversation memory** — follow-up questions keep context within the same thread
- 🏠 **Fully local** — the LLM runs on your machine via Ollama; no external AI API needed

---

## 🏗️ Architecture

```
frontend/          React + Vite (port 5173)
    ↕ fetch /chat/stream   (SSE)
    ↕ fetch /products/:slug
ai/                FastAPI backend (port 8000)
    ↕ LangGraph agent
    ↕ Ollama (local LLM)
    ↕ Products API (external, with appcode header)
```

**Streaming flow:**
1. User sends a message → `POST /chat/stream`
2. LangGraph agent decides whether to call the `search_products` tool
3. The tool hits the products API and returns results
4. The model writes its reply — tokens are streamed back via SSE as they are generated
5. The frontend renders product cards, then the reply text below them

**SSE event sequence:**

| Event | Payload | When |
|---|---|---|
| `meta` | `{thread_id}` | First, once |
| `tool_call` | `{name, args}` | When the model searches |
| `products` | `{products: [...]}` | Full product rows from each search |
| `token` | `{text}` | Each word of the reply |
| `done` | `{reply}` | Complete reply, last |
| `error` | `{message}` | On failure |

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| LLM | [Ollama](https://ollama.com) + Qwen 2.5 (7B) |
| Agent | [LangGraph](https://github.com/langchain-ai/langgraph) |
| Backend | [FastAPI](https://fastapi.tiangolo.com) + [uvicorn](https://www.uvicorn.org) |
| HTTP client | [httpx](https://www.python-httpx.org) (async) |
| Frontend | [React 18](https://react.dev) + [Vite](https://vitejs.dev) |
| Streaming | Fetch API + `ReadableStream` (browser-native, no library) |

---

## 📁 Project Structure

```
langgraph--streaming/
├── ai/                        # Python backend
│   ├── server.py              # FastAPI app — /chat, /chat/stream, /products/{slug}
│   ├── graph.py               # LangGraph agent definition + system prompt
│   ├── tools.py               # search_products tool (calls the products API)
│   ├── requirements.txt
│   ├── .env.example
│   └── .gitignore
├── frontend/                  # React frontend
│   ├── src/
│   │   ├── App.jsx            # Chat UI, product cards, detail modal
│   │   ├── App.css
│   │   ├── api.js             # streamChat() — reads SSE with fetch
│   │   └── main.jsx
│   ├── vite.config.js         # Dev proxy → backend
│   ├── package.json
│   └── .env.example
└── .vscode/
    └── settings.json          # Points VS Code at the venv interpreter
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **[Ollama](https://ollama.com)** installed and running

### 1. Pull the LLM model

```bash
ollama pull qwen2.5:7b
```

### 2. Backend setup

```bash
cd ai

# Create a virtual environment
python -m venv .venv

# Activate it
# Windows:
.\.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
copy .env.example .env     # Windows
cp .env.example .env       # macOS / Linux
# Edit .env with your values (see Configuration below)

# Start the server
python server.py
# → http://127.0.0.1:8000
```

### 3. Frontend setup

```bash
cd frontend

npm install

# (Optional) configure backend URL
copy .env.example .env     # Windows
cp .env.example .env       # macOS / Linux

npm run dev
# → http://localhost:5173
```

Open **http://localhost:5173** in your browser.

---

## ⚙️ Configuration

### `ai/.env`

```env
# Ollama
OLLAMA_MODEL=qwen2.5:7b
OLLAMA_BASE_URL=http://localhost:11434

# Products API
PRODUCTS_API_URL=https://your-products-api.example.com/v2
APP_CODE=your-app-code
```

### `frontend/.env` *(optional)*

```env
# Where the Python backend runs (used by the Vite dev proxy)
BACKEND_URL=http://127.0.0.1:8000
```

---

## 📡 API Endpoints

### `POST /chat`
Full response after the model finishes. Good for simple integrations.

**Request:**
```json
{ "message": "show me polo shirts", "thread_id": "optional-uuid" }
```

**Response:**
```json
{
  "thread_id": "...",
  "reply": "Here are some polo shirts...",
  "tool_calls": [{ "name": "search_products", "args": {...} }],
  "products": [{ "id": 123, "title": "...", ... }]
}
```

### `POST /chat/stream`
Streams the reply as [Server-Sent Events](#-sse-event-sequence). Use this for the best UX.

### `GET /products/{slug}`
Proxies a single product detail request to the products API (adds the required `appcode` header).

### `GET /health`
```json
{ "status": "ok" }
```

---

## 💻 Calling the Stream from JavaScript

```js
import { streamChat } from "./api.js";

await streamChat({
  message: "cheapest panjabi under 2000 taka",
  threadId: crypto.randomUUID(),
  onToken:    (text)     => { /* append text to UI */ },
  onProducts: (products) => { /* render product cards */ },
  onDone:     (reply)    => { /* streaming finished */ },
  onError:    (message)  => { /* show error */ },
});
```

---

## 🔄 How the LangGraph Agent Works

```
User message
    │
    ▼
 agent node  ──── decides to search ────►  tools node
    │                                           │
    │◄──────── tool result (compact JSON) ──────┘
    │
    ▼
 agent node  ──── writes reply ──► streamed tokens → client
```

The model receives a compact version of the product data (title, code, price, availability). The **full** product rows are passed as a tool artifact directly to the client and never sent to the LLM — keeping the context window small for local models.

---

## 📄 License

MIT
