# FastAPI LLM Gateway Simulator with Fallback Routing

A Python project that demonstrates how an LLM gateway can route requests across providers when one fails. It combines a FastAPI gateway, Redis-backed rate limiting, per-team budget controls, and a Streamlit control-room dashboard. The providers are simulated: this project makes no external LLM API calls and needs no provider credentials.

## What the simulator demonstrates

- **Multi-provider fallback routing:** send a request through mock ProviderA, ProviderB, and ProviderC implementations; use the dashboard to simulate a provider outage and observe failover.
- **Team-aware rate limiting:** Redis Lua token-bucket limits with an automatic in-memory fallback when Redis is unavailable.
- **Budget controls:** per-team budgets with request pre-authorization to prevent concurrent requests from exceeding a budget.
- **Operational visibility:** live request events, provider status, spend statistics, Prometheus metrics, and a Streamlit dashboard.
- **Repeatable local demos:** Docker Compose starts the gateway, dashboard, and Redis without paid APIs or secrets.

## Architecture

```text
Team clients ──► FastAPI gateway ──► Mock ProviderA
                       │             ├─ Mock ProviderB (fallback)
                       │             └─ Mock ProviderC (fallback)
                       ├─ Redis: token-bucket rate limits and event log
                       └─ In-memory fallback when Redis is unavailable

Streamlit control room ◄── gateway stats, events, and provider controls
```

## Quick start with Docker Compose

```bash
git clone https://github.com/BRADWIN5070/llm-gateway-with-fallback-routing.git
cd llm-gateway-with-fallback-routing
docker compose up --build
```

Open the dashboard at <http://localhost:8501> and the FastAPI interactive API docs at <http://localhost:8000/docs>. The Compose setup starts Redis as well as the gateway and dashboard.

## Run locally

```bash
pip install -r requirements.txt
redis-server  # optional; the gateway falls back to in-memory rate limits and events
uvicorn main:app --reload
```

In another terminal, start the dashboard:

```bash
streamlit run dashboard.py
```

To generate sample traffic, run `python simulator.py` while the gateway is running.

## API and controls

- `POST /v1/chat` — submit a prompt with the demo team key in the `X-API-Key` header.
- `GET /stats` and `GET /events` — inspect gateway activity and the event feed.
- `GET /metrics` — expose Prometheus metrics.
- `POST /control/provider/{provider_name}` and `POST /control/reset` — control mock provider failures and reset the demo state.

## Important limitations

This is an educational **LLM gateway simulator**, not a production gateway. Providers return mock responses, the example team keys are demo credentials, and state is held in process memory or Redis. Do not expose it publicly with real user traffic or treat its sample costs as actual provider pricing.

## Project links

- [Source code and issues](https://github.com/BRADWIN5070/llm-gateway-with-fallback-routing)
- [FastAPI gateway implementation](https://github.com/BRADWIN5070/llm-gateway-with-fallback-routing/blob/main/main.py)
- [Streamlit dashboard](https://github.com/BRADWIN5070/llm-gateway-with-fallback-routing/blob/main/dashboard.py)
