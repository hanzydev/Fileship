import asyncio
import gc
import time
import weakref
from collections.abc import Callable, Iterator
from types import SimpleNamespace

import pytest

from fileship_ml import models

DELAY = 0.05


class Model:
    pass


class Loader:
    ref: Callable[[], Model | None]

    def __call__(self) -> Model:
        model = Model()
        self.ref = weakref.ref(model)
        return model


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(models, 'sys', SimpleNamespace(platform='linux'), raising=False)
    monkeypatch.setattr(models, 'TRIM_DELAY', DELAY, raising=False)
    monkeypatch.setattr(models, '_trimming', SimpleNamespace(pending=False), raising=False)
    monkeypatch.setattr(models, '_config', SimpleNamespace(preset='low', threads=1))
    monkeypatch.setattr(models, '_entries', {})
    gc.disable()
    yield
    gc.enable()


def test_trims_after_the_keep_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    load = Loader()
    freed: list[bool] = []
    monkeypatch.setattr(models, '_trim', lambda: freed.append(load.ref() is None), raising=False)

    async def run() -> None:
        async with models.use('model', load, DELAY * 3):
            pass
        await asyncio.sleep(DELAY * 8)

    asyncio.run(run())
    assert freed == [False, True]


def test_throttles_trims(monkeypatch: pytest.MonkeyPatch) -> None:
    trims: list[float] = []
    monkeypatch.setattr(models, '_trim', lambda: trims.append(time.monotonic()), raising=False)

    async def use() -> None:
        async with models.use('model', Model, 60):
            pass

    async def run() -> None:
        for _ in range(50):
            await use()
        await asyncio.sleep(DELAY * 3)
        assert len(trims) == 1

        trims.clear()
        start = time.monotonic()
        while time.monotonic() - start < DELAY * 10:
            await use()
            await asyncio.sleep(DELAY / 10)
        assert len(trims) in range(3, 11)

    asyncio.run(run())


def test_trims_after_a_use_that_outlives_its_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    load = Loader()
    freed: list[bool] = []
    monkeypatch.setattr(models, '_trim', lambda: freed.append(load.ref() is None), raising=False)

    async def run() -> None:
        async with models.use('model', load):
            models.configure('high', 2)
            await asyncio.sleep(DELAY * 3)
            assert freed == [False]
        await asyncio.sleep(DELAY * 3)

    asyncio.run(run())
    assert freed == [False, True]
