import asyncio
import random

MAX_REQUEST_COST = 0.01


class FakeProvider:
    def __init__(self, name, failure_rate=0.0, delay=0.2):
        self.name = name
        self.failure_rate = failure_rate
        self.delay = delay
        self.crashed = False
        self.successes = 0
        self.failures = 0
        self.total_cost = 0.0

    async def chat(self, prompt):
        await asyncio.sleep(self.delay)
        if self.crashed or random.random() < self.failure_rate:
            self.failures += 1
            raise Exception(f"{self.name} is down")
        cost = round(random.uniform(0.001, MAX_REQUEST_COST), 4)
        self.successes += 1
        self.total_cost = round(self.total_cost + cost, 4)
        return {"text": f"Response from {self.name}", "cost": cost}

    def snapshot(self):
        return {
            "name": self.name,
            "crashed": self.crashed,
            "failure_rate": self.failure_rate,
            "delay": self.delay,
            "successes": self.successes,
            "failures": self.failures,
            "total_cost": self.total_cost,
        }


ProviderA = FakeProvider("ProviderA", failure_rate=0.0, delay=0.2)
ProviderB = FakeProvider("ProviderB", failure_rate=0.0, delay=0.2)
ProviderC = FakeProvider("ProviderC", failure_rate=0.0, delay=0.2)

PROVIDERS = [ProviderA, ProviderB, ProviderC]
PROVIDER_MAP = {p.name.lower(): p for p in PROVIDERS}
