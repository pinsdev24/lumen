import asyncio

from app.services.health import run_checks


async def test_reports_each_dependency_without_raising() -> None:
    async def ok() -> None:
        return None

    async def down() -> None:
        raise ConnectionError("refused")

    async def slow() -> None:
        await asyncio.sleep(1)

    results = {r.name: r for r in await run_checks({"a": ok, "b": down, "c": slow}, 0.05)}

    assert results["a"].ok
    assert not results["b"].ok and "refused" in results["b"].detail
    assert not results["c"].ok and "timed out" in results["c"].detail
