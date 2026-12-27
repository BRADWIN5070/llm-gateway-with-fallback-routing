import asyncio
from collections import Counter
import random

import httpx

API_KEYS = ["sk-team-marketing", "sk-team-support", "sk-team-research"]
BASE = "http://localhost:8000"


async def send_request(client, key, results):
    try:
        r = await client.post(
            f"{BASE}/v1/chat",
            params={"prompt": "hello"},
            headers={"X-Api-Key": key},
            timeout=5.0,
        )
        results[(key, r.status_code)] += 1
        print(f"{key} → {r.status_code}")
    except Exception as e:
        results[(key, "error")] += 1
        print(f"{key} → error {e}")


async def main():
    results = Counter()
    async with httpx.AsyncClient() as client:
        tasks = [send_request(client, random.choice(API_KEYS), results) for _ in range(200)]
        await asyncio.gather(*tasks)

    print("\n--- Summary ---")
    for key in API_KEYS:
        counts = {status: count for (k, status), count in sorted(results.items(), key=lambda x: str(x[0][1])) if k == key}
        print(f"{key}: {counts}")


if __name__ == "__main__":
    asyncio.run(main())
