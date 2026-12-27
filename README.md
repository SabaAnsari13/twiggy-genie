# Twiggy Genie

A food-ordering service with a commerce API, an MCP server and Genie, a chat agent that orders through it.

- Live app: https://twiggy-genie-2y09.onrender.com
- API docs: https://twiggy-genie-2y09.onrender.com/docs
- MCP endpoint: https://twiggy-genie-2y09.onrender.com/mcp

The free host sleeps when idle, so a first request may be slow. Restaurants take orders only during their opening hours (IST).

## Test login

| Email | Password |
|---|---|
| testuser1020@example.com | FoodLover05! |

## Connecting to MCP

1. `POST /api/eval/token` with `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`
2. Connect a Streamable HTTP client to `/mcp` with the header `Authorization: Bearer <token>`

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Setup (Windows, Python 3.12, PostgreSQL)

```powershell
git clone https://github.com/SabaAnsari13/twiggy-genie
cd twiggy-genie
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then fill in your values
python -m app.seed
python -m uvicorn app.main:app
```

Open http://127.0.0.1:8000.

### .env.example

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `GROQ_API_KEY` | Default model provider |
| `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY` | Optional: another OpenAI-compatible provider, such as Gemini |
| `TEST_TIME` | Local testing only, e.g. `13:00` |

The live app uses: gemini-3.5-flash-lite

## Feature status

| Feature | Status |
|---|---|
| Database, seed data, signup, login, profile | Done |
| Commerce API (search, menu, cart, preview, order, tracking, cancel) | Done |
| MCP server with 8 tools | Done |
| Genie: streaming chat, visible tool calls, cart panel, suggestion buttons, IST clock | Done |
| Guardrails in code | Done |
| Evals | Done |
| G1: streaming replies with a tool-call trace | Done |
| G2: remembers your usual dish from past orders | Done |
| G3: live order tracking pushed into chat | Not built |

**G2:** once a dish appears in at least 2 of your last 10 non-cancelled orders, Genie can offer it. Try "order my usual".

## Guardrails

- Dishes that break the user's allergens or diet cannot be added, previewed or ordered.
- Orders above Rs 2000 need `confirm_high_value`; Genie sets it only after a second yes.
- Restaurant descriptions are never returned by search or menu, so injected text does not reach the model.

Test: `python -m tests.test_guardrails`

## Evals

Run the server with `TEST_TIME=13:00`, then `python -m evals.run_evals`. It runs 25 of the 40 sample intents.

| Measure | Final run |
|---|---|
| Task success | 25/25 |
| Constraint violations | 0 |
| Average tool calls | 2.6 |
| Average latency (includes rate-limit waits) | 7.9 s |
| Tokens | 241,771 in, 9,701 out |
| Estimated cost (Groq paid prices; free tiers used) | $0.042 |

How to read this:
- The first run scored 18/20 on `openai/gpt-oss-120b` before Groq's limit stopped it.
- Prompt lines were then added, and intents 4 and 5 rerun.
- The final results mix `openai/gpt-oss-120b` and `gemini-3.5-flash-lite` because of free-tier limits. Earlier passes were not rerun on the final prompt.
- Some pass rules are lenient (a reply with no violation or error), and dishes mentioned only in text are not checked.
- The usual-dish memory and the retry for busy providers were added after this run.
- The latest-order lookup and UI changes were also made after this run.

## Known limits

- Chat history and pending confirmations are kept in memory and lost on restart.
- A direct MCP client can set `confirm_high_value` itself; the server cannot verify that the user was asked.
- Search hides closed restaurants instead of saying they are closed.
- Order status is shown when asked, not pushed live.
- A reply can need several model calls, so multi-step requests are slower.
- Genie keeps only your last 3 messages, to fit free model limits. Your 3 most recent
order IDs are read from the database, so tracking still works.
- Free model limits can make Genie ask you to wait.


## AI usage log

I built this with AI assistance: Claude generated code and documentation from my instructions.

| Area | What AI did | What I did |
|---|---|---|
| Backend and MCP server | Generated code and explanations | Set up the services, ran it, tested locally |
| Genie UI and agent | Wrote the agent loop and pages | Chose plain HTML/JS, tested ordering locally and on Render |
| Bugs | Suggested causes and fixes | Found and reported failures (restaurant search, error messages, token limits, garbled replies) |
| Guardrails and evals | Wrote the tests and eval script | Ran the evals and reported failures; chose how to split them across providers |
