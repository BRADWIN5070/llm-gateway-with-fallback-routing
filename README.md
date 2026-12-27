# AcmeCorp AI — LLM Gateway Control Room Simulator

## Problem
Every company using LLMs directly across teams faces: runaway budgets, provider outages,
rate-limit storms, and zero visibility into cost per team.

## Solution
A central LLM gateway that every request passes through:
- Per-team API keys
- Per-team Redis token-bucket rate limiting (atomic Lua, with automatic in-memory fallback when Redis is offline)
- Per-team budget enforcement with pre-authorization
- Automatic multi-provider failover (`ProviderA` → `ProviderB` → `ProviderC`)
- Live Streamlit dashboard with controls, alert feed, and cost prediction
- A built-in simulator so the whole thing is demoable without real API keys

## Why this is unique
Unlike open-source LLM gateways (LiteLLM, Portkey), this ships with:
1. A **playable control room** — crash providers, fire traffic, reset, all from the UI
2. A **simulator** — deterministic, no real API costs, perfect for demos and grading
3. **Cost Prophet** — extrapolates remaining requests per team from live average cost
4. **Live alert feed** — every failover / limit / block appears in real time

## Architecture
```text
Team A ─┐
Team B ─┼─► FastAPI Gateway ─► ProviderA
Team C ─┘ │                    ├─ ProviderB (fallback)
          │                    └─ ProviderC (fallback)
          ├─ Redis: rate limits + event log
          └─ Stats: budgets, cost, fallbacks

Streamlit Dashboard ◄── /stats, /events, /control/*
```

## Run (Docker Compose)
```bash
docker compose up --build
# dashboard: http://localhost:8501
# gateway:   http://localhost:8000/docs
```

## Run (Local)
```bash
pip install -r requirements.txt
docker run -d -p 6379:6379 redis:7   # optional; falls back to in-memory if Redis is offline
uvicorn main:app --reload
streamlit run dashboard.py
```

## Traffic Simulator
```bash
python simulator.py
```

## Tests
```bash
pytest tests/test_gateway.py -v
```
