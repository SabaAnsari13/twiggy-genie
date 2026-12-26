# Architecture

```mermaid
flowchart LR
  B[Browser: HTML/JS] -->|REST| API[FastAPI]
  B -->|POST /api/chat, streamed| G[Genie agent]
  G <-->|tool calling| L[LLM: Groq or Gemini]
  G -->|MCP over HTTP| M["/mcp: 8 tools"]
  X[External MCP client] -->|Bearer token| M
  API --> R[commerce.py: all rules]
  M --> R
  R --> DB[(PostgreSQL on Neon)]
```

FastAPI, Genie and the MCP server run in one Render service.

## Data model

```mermaid
erDiagram
  restaurants ||--o{ dishes : serves
  users ||--o{ tokens : has
  users ||--o{ cart_items : holds
  dishes ||--o{ cart_items : in
  users ||--o{ previews : requests
  users ||--o{ orders : places
  previews ||--o| orders : "becomes at most one"
```

- A cart is the user's rows in `cart_items`.
- A preview stores a snapshot of the cart with an expiry; its id is the confirmation id.
- An order copies its items, so history does not change. Status is calculated from `placed_at`.

## Trade-offs

| Choice | Benefit | Cost |
|---|---|---|
| Rules only in `commerce.py` | REST and MCP cannot disagree | Thin wrappers to maintain |
| Plain HTML/JS | No build step, easy to read | Manual UI updates |
| Hand-written tool loop | Full control of the confirmation gate | No framework retries or tracing |
| Genie calls its own MCP server | Same path as external clients | Extra local HTTP call |
| Chat sessions in memory | Simple | Lost on restart; single instance only |
| Trimmed history and tool results | Fits free token limits | Genie forgets older turns |
| Status from time | No background worker | Simulated tracking |
| Only token hashes stored | A database leak exposes no usable tokens | Tokens do not expire |
| Free tiers | No cost | Cold starts and rate limits |
