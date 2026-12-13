import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fallback import FallbackEngine  # noqa: E402

from openjarvis.engine._base import EngineConnectionError  # noqa: E402


class Fake:
    def __init__(self, fail=False, fail_after=None):
        self.fail, self.fail_after, self.seen = fail, fail_after, []

    def generate(self, messages, *, model, **kwargs):
        self.seen.append(model)
        if self.fail:
            raise EngineConnectionError("429")
        return {"content": model}

    async def stream(self, messages, *, model, **kwargs):
        if self.fail:
            raise EngineConnectionError("429")
        yield model
        if self.fail_after:
            raise EngineConnectionError("cut")


def make(first, second):
    return FallbackEngine([("a", "cloud-model", first), ("b", "local-model", second)])


def collect(engine):
    async def run():
        return [t async for t in engine.stream([], model="ignored")]

    return asyncio.run(run())


def test_first_tier_wins():
    second = Fake()
    result = make(Fake(), second).generate([], model="ignored")
    assert result["content"] == "cloud-model"
    assert second.seen == []


def test_failure_moves_to_next_tier():
    engine = make(Fake(fail=True), Fake())
    assert engine.generate([], model="ignored")["content"] == "local-model"
    assert collect(engine) == ["local-model"]


def test_all_tiers_failing_raises():
    with pytest.raises(EngineConnectionError):
        make(Fake(fail=True), Fake(fail=True)).generate([], model="ignored")


def test_no_switch_after_partial_answer():
    with pytest.raises(EngineConnectionError):
        collect(make(Fake(fail_after=True), Fake()))
