import asyncio
from collections import deque
import json
import os
import time

import redis.asyncio as redis

RATE_LIMITS = {
    "Marketing": {"max_requests": 5, "window_seconds": 10},
    "Support":   {"max_requests": 10, "window_seconds": 10},
    "Research":  {"max_requests": 3, "window_seconds": 10},
}

LUA_SCRIPT = """
local key = KEYS[1]
local max_requests = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local now = tonumber(ARGV[3])

local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(bucket[1])
local last_refill = tonumber(bucket[2])

if tokens == nil then
    tokens = max_requests
    last_refill = now
end

local elapsed = now - last_refill
local refill = (elapsed / window) * max_requests
tokens = math.min(max_requests, tokens + refill)

if tokens >= 1 then
    tokens = tokens - 1
    redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', key, math.ceil(window * 2))
    return 1
else
    redis.call('HMSET', key, 'tokens', tokens, 'last_refill', last_refill)
    return 0
end
"""


class RedisClient:
    def __init__(self, host: str | None = None, port: int | None = None):
        self.host = host or os.getenv("REDIS_HOST", "localhost")
        self.port = port if port is not None else int(os.getenv("REDIS_PORT", "6379"))
        self.client = redis.Redis(
            host=self.host,
            port=self.port,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        self._lua = self.client.register_script(LUA_SCRIPT)
        self.connected = False
        self.last_error: str | None = None
        # Fallback stores used automatically when Redis is unreachable
        self._memory_buckets: dict[str, tuple[float, float]] = {}
        self._memory_lock = asyncio.Lock()
        self._memory_events: deque[dict] = deque(maxlen=200)

    async def ping(self) -> bool:
        try:
            await self.client.ping()
            self.connected = True
            self.last_error = None
            return True
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            return False

    async def _check_memory(self, team_name: str, cfg: dict) -> bool:
        max_requests = cfg["max_requests"]
        window = cfg["window_seconds"]
        async with self._memory_lock:
            now = time.time()
            tokens, last_refill = self._memory_buckets.get(team_name, (float(max_requests), now))
            elapsed = now - last_refill
            refill = (elapsed / window) * max_requests
            tokens = min(float(max_requests), tokens + refill)
            if tokens >= 1:
                self._memory_buckets[team_name] = (tokens - 1.0, now)
                return True
            self._memory_buckets[team_name] = (tokens, last_refill)
            return False

    async def check_rate_limit(self, team_name: str) -> bool:
        cfg = RATE_LIMITS.get(team_name)
        if not cfg:
            return True

        if self.connected:
            key = f"ratelimit:{team_name}"
            try:
                allowed = await self._lua(
                    keys=[key],
                    args=[cfg["max_requests"], cfg["window_seconds"], time.time()],
                )
                return allowed == 1
            except Exception as exc:
                self.connected = False
                self.last_error = str(exc)

        return await self._check_memory(team_name, cfg)

    async def publish_event(self, event: dict):
        if self.connected:
            try:
                await self.client.lpush("events", json.dumps(event))
                await self.client.ltrim("events", 0, 199)  # keep last 200 events
                return
            except Exception as exc:
                self.connected = False
                self.last_error = str(exc)
        self._memory_events.appendleft(event)

    async def get_events(self):
        if self.connected:
            try:
                raw = await self.client.lrange("events", 0, 199)
                return [json.loads(e) for e in raw]
            except Exception as exc:
                self.connected = False
                self.last_error = str(exc)
        return list(self._memory_events)

    async def reset(self):
        self._memory_buckets.clear()
        self._memory_events.clear()
        if self.connected:
            try:
                keys = [f"ratelimit:{name}" for name in RATE_LIMITS] + ["events"]
                await self.client.delete(*keys)
            except Exception as exc:
                self.connected = False
                self.last_error = str(exc)

    async def close(self):
        await self.client.aclose()
