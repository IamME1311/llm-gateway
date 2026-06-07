# LLM Gateway + Observability

An **OpenAI-compatible proxy gateway** that routes chat-completion requests to
**OpenAI, Anthropic, and Gemini** through [LiteLLM](https://github.com/BerriAI/litellm),
logs every request, and serves a **real-time observability dashboard** tracking cost,
latency, token usage, error rate, and a per-model comparison.

Drop-in compatible: point any OpenAI SDK at `http://localhost:8080/v1` and it just works.

![Dashboard](docs/dashboard.png)

---

## Features

- **One endpoint, many providers** — `POST /v1/chat/completions`, model chosen per request.
- **Config-driven model registry** — add models by editing `config/models.yaml`, no code change.
- **Full observability** — tokens, USD cost, latency, status, and cache hits per request in Postgres.
- **Dashboard** — 4 charts (daily cost, latency p50/p95/p99, token usage, error rate) + sortable
  model table + live stat cards, auto-refreshing every 30s. Neobrutalist UI.
- **API-key auth** — `X-API-Key` header validated against `GATEWAY_API_KEYS`.
- **Rate limiting** — sliding window, 100 req/min/key (configurable).
- **Response caching** — identical requests served free from cache.
- **Cost-free demo mode** — a built-in **mock provider** (`mock-fast`, `mock-smart`) and a
  `seed.py` script populate a realistic dashboard with **zero API spend**.
- **Graceful degradation** — runs **without Redis** (in-memory fallback) and **without Docker**.

---

## Architecture

```
Client (OpenAI format)  ──POST /v1/chat/completions, X-API-Key──▶  FastAPI Gateway
                                                                     │ auth → rate limit → cache
                                                                     ▼
                                                                 LiteLLM router ──▶ OpenAI / Anthropic / Gemini
                                                                     │              (or mock provider)
                                                                     ▼
                                                       PostgreSQL  (provider, model, tokens, cost, latency, status)
                                                                     │
                                                                     ▼
                                                   Dashboard  ◀── GET /api/metrics  (Chart.js, 30s refresh)
```

---

## Run it — Option A: locally, no Docker (Windows / Python 3.14)

Requires a local PostgreSQL and Python 3.14 (`py`). Redis is **optional** — leave
`REDIS_URL` blank to use the in-memory fallback.

```powershell
# 1. Create the database (once)
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres llmgateway

# 2. Install deps
cd llm-gateway
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt

# 3. Configure
copy .env.example .env        # edit if your Postgres password differs

# 4. Seed realistic demo data (cost-free)
py scripts\seed.py

# 5. Run
py -m uvicorn api.main:app --reload --port 8080
```

Open **http://localhost:8080**.

## Run it — Option B: Docker (full stack)

```bash
cp .env.example .env
docker compose up --build
# api on :8080, postgres on :5432, redis on :6379
docker compose exec api py scripts/seed.py   # optional demo data
```

---

## Configuration (`.env`)

| Var | Purpose |
|-----|---------|
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` | Provider keys (blank = config-only) |
| `GATEWAY_API_KEYS` | Comma-separated client keys accepted via `X-API-Key` |
| `DATABASE_URL` | Postgres DSN |
| `REDIS_URL` | Redis DSN — **blank = in-memory fallback** |
| `RATE_LIMIT_PER_MIN` | Requests/min per key (default 100) |
| `CACHE_TTL_SECONDS` | Response cache TTL (default 300) |
| `MOCK_MODE` | `true` forces all calls through the cost-free mock provider |

**Add a model:** edit `config/models.yaml` under the right provider — that's it.

---

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/v1/chat/completions` | OpenAI-compatible chat completion (auth required) |
| GET | `/v1/models` | List configured models |
| GET | `/api/metrics` | Aggregated dashboard data |
| GET | `/api/metrics/raw?limit=&offset=` | Recent raw request rows |
| GET | `/health` | Liveness + provider/redis/db status |
| GET | `/` | Dashboard UI |

### Example (cost-free mock — no API keys needed)

```bash
curl http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-API-Key: demo-key-123" \
  -d '{"model":"mock-fast","messages":[{"role":"user","content":"Hello!"}]}'
```

### Example (real provider, with a key set)

```bash
curl http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-API-Key: demo-key-123" \
  -d '{"model":"claude-haiku-4-5","messages":[{"role":"user","content":"Hello!"}]}'
```

---

## Tech stack

FastAPI · LiteLLM · PostgreSQL (asyncpg) · Redis (with in-memory fallback) ·
Chart.js · Docker Compose · Python 3.14
