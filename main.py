import asyncio
from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from pydantic import BaseModel

from fake_providers import MAX_REQUEST_COST, PROVIDERS
from redis_client import RedisClient

redis_client = RedisClient()
budget_lock = asyncio.Lock()

TEAMS = {
    "sk-team-marketing": {"name": "Marketing", "budget": 10.0, "spent": 0.0},
    "sk-team-support":   {"name": "Support",   "budget": 10.0, "spent": 0.0},
    "sk-team-research":  {"name": "Research",  "budget": 10.0, "spent": 0.0},
}
RESERVED = {key: 0.0 for key in TEAMS}

STATS = {
    "total_requests": 0,
    "total_errors": 0,
    "total_fallbacks": 0,
    "total_cost": 0.0,
    "provider_failures": {"ProviderA": 0, "ProviderB": 0, "ProviderC": 0},
    "rate_limited": 0,
    "budget_blocked": 0,
}

REQUESTS_TOTAL = Counter(
    "gateway_requests_total",
    "Total gateway requests by team and status",
    ["team", "status"],
)
PROVIDER_CALLS_TOTAL = Counter(
    "gateway_provider_calls_total",
    "Total provider attempts by provider and outcome",
    ["provider", "outcome"],
)
TEAM_SPEND_GAUGE = Gauge(
    "gateway_team_spend_dollars",
    "Current spend per team in dollars",
    ["team"],
)


class ProviderControl(BaseModel):
    crashed: bool


async def log_event(kind: str, message: str):
    await redis_client.publish_event({
        "ts": time.time(),
        "kind": kind,
        "message": message,
    })


@asynccontextmanager
async def lifespan(app: FastAPI):
    connected = await redis_client.ping()
    if connected:
        await log_event("ok", f"🟢 Connected to Redis ({redis_client.host}:{redis_client.port})")
    else:
        await log_event("warn", f"⚠️ Redis offline ({redis_client.last_error}) — using in-memory fallback")
    for team in TEAMS.values():
        TEAM_SPEND_GAUGE.labels(team=team["name"]).set(team["spent"])
    yield
    await redis_client.close()


app = FastAPI(title="LLM Gateway Simulator", lifespan=lifespan)


@app.get("/")
async def root():
    return {
        "service": "LLM Gateway Simulator",
        "redis_connected": redis_client.connected,
        "docs": "/docs",
        "stats": "/stats",
        "events": "/events",
        "metrics": "/metrics",
        "dashboard": "http://localhost:8501",
    }


@app.get("/metrics")
async def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/v1/chat")
async def chat(prompt: str, x_api_key: str = Header(...)):
    team = TEAMS.get(x_api_key)
    if not team:
        REQUESTS_TOTAL.labels(team="unknown", status="401").inc()
        raise HTTPException(401, "Unknown team")

    # Rate limit
    if not await redis_client.check_rate_limit(team["name"]):
        STATS["total_errors"] += 1
        STATS["rate_limited"] += 1
        REQUESTS_TOTAL.labels(team=team["name"], status="429").inc()
        await log_event("warn", f"🚫 {team['name']} rate limited")
        raise HTTPException(429, f"Rate limit exceeded for {team['name']}")

    # Budget (pre-authorized so concurrent requests cannot overshoot)
    async with budget_lock:
        if team["spent"] + RESERVED[x_api_key] + MAX_REQUEST_COST > team["budget"]:
            STATS["total_errors"] += 1
            STATS["budget_blocked"] += 1
            REQUESTS_TOTAL.labels(team=team["name"], status="402").inc()
            await log_event("warn", f"💸 {team['name']} budget exceeded")
            raise HTTPException(402, "Budget exceeded")
        RESERVED[x_api_key] = round(RESERVED[x_api_key] + MAX_REQUEST_COST, 4)

    STATS["total_requests"] += 1
    log_steps = []
    try:
        for index, provider in enumerate(PROVIDERS):
            try:
                result = await provider.chat(prompt)
                cost = result["cost"]
                async with budget_lock:
                    RESERVED[x_api_key] = round(max(0.0, RESERVED[x_api_key] - MAX_REQUEST_COST), 4)
                    team["spent"] = round(team["spent"] + cost, 4)
                    TEAM_SPEND_GAUGE.labels(team=team["name"]).set(team["spent"])

                STATS["total_cost"] = round(STATS["total_cost"] + cost, 4)
                PROVIDER_CALLS_TOTAL.labels(provider=provider.name, outcome="ok").inc()
                REQUESTS_TOTAL.labels(team=team["name"], status="200").inc()

                if index == 0:
                    log_steps.append(provider.name)
                else:
                    log_steps.append(f"retrying on {provider.name}")
                    STATS["total_fallbacks"] += 1
                log_steps.append(f"OK (cost ${cost:.4f})")

                msg = f"[{team['name']}] " + " → ".join(log_steps)
                print(msg)
                await log_event("ok", msg)
                return {
                    "team": team["name"],
                    "provider": provider.name,
                    "prompt": prompt,
                    "text": result["text"],
                    "cost": cost,
                    "spent": team["spent"],
                    "ok": True,
                }
            except Exception:
                STATS["provider_failures"][provider.name] += 1
                PROVIDER_CALLS_TOTAL.labels(provider=provider.name, outcome="fail").inc()
                if index == 0:
                    log_steps.append(f"{provider.name} failed")
                    await log_event("error", f"💥 {provider.name} failed")
                else:
                    log_steps.append(f"retrying on {provider.name} failed")

        async with budget_lock:
            RESERVED[x_api_key] = round(max(0.0, RESERVED[x_api_key] - MAX_REQUEST_COST), 4)

        STATS["total_errors"] += 1
        REQUESTS_TOTAL.labels(team=team["name"], status="503").inc()
        log_steps.append("all providers failed (503)")
        msg = f"[{team['name']}] " + " → ".join(log_steps)
        print(msg)
        await log_event("error", msg)
        raise HTTPException(503, "All providers failed")
    except HTTPException:
        raise
    except Exception:
        async with budget_lock:
            RESERVED[x_api_key] = round(max(0.0, RESERVED[x_api_key] - MAX_REQUEST_COST), 4)
        raise


@app.post("/control/provider/{provider_name}")
async def control_provider(provider_name: str, body: ProviderControl):
    for p in PROVIDERS:
        if p.name == provider_name:
            p.crashed = body.crashed
            await log_event("warn", f"🔧 {provider_name} crashed={body.crashed}")
            return {"provider": provider_name, "crashed": p.crashed}
    raise HTTPException(404, "Unknown provider")


@app.get("/stats")
async def stats():
    return {
        "stats": STATS,
        "teams": TEAMS,
        "providers": [{"name": p.name, "crashed": p.crashed} for p in PROVIDERS],
    }


@app.get("/events")
async def events():
    return {"events": await redis_client.get_events()}


@app.post("/control/reset")
async def reset():
    async with budget_lock:
        for key, team in TEAMS.items():
            team["spent"] = 0.0
            RESERVED[key] = 0.0
            TEAM_SPEND_GAUGE.labels(team=team["name"]).set(0.0)
    await redis_client.reset()
    STATS.update({
        "total_requests": 0,
        "total_errors": 0,
        "total_fallbacks": 0,
        "total_cost": 0.0,
        "provider_failures": {"ProviderA": 0, "ProviderB": 0, "ProviderC": 0},
        "rate_limited": 0,
        "budget_blocked": 0,
    })
    for p in PROVIDERS:
        p.crashed = False
    await log_event("ok", "🔄 System reset")
    return {"status": "reset done"}
