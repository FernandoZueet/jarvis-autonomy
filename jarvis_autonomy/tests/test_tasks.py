"""Scheduler domain tests using a real SQLite file and injected clock."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from jarvis_api.database import initialize_database, make_engine
from jarvis_api.tasks.models import Cron, Interval, Once, TaskDefinition
from jarvis_api.tasks.scheduler import TaskScheduler
from jarvis_api.tasks.store import HISTORY_LIMIT, TaskConflict, TaskNotFound, TaskStore

NOW = int(datetime(2026, 12, 30, 11, tzinfo=UTC).timestamp())


@pytest.fixture
def store(tmp_path):
    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    yield TaskStore(engine)
    engine.dispose()


def definition(schedule=None, **kwargs):
    return TaskDefinition(name="Test task", schedule=schedule or Interval(seconds=60),
                          handler="test.record", **kwargs)


def test_cron_timezone_and_validation():
    cron = Cron(expression="0 9 * * *", timezone="America/Sao_Paulo")
    assert cron.next_after(NOW) == NOW + 3600
    assert cron.next_after(NOW + 3600) == NOW + 90000
    for expression in ("* * * * * *", "@daily", "R * * * *", "65 * * * *"):
        with pytest.raises(ValidationError):
            Cron(expression=expression)
    with pytest.raises(ValidationError):
        Cron(expression="* * * * *", timezone="Not/AZone")
    with pytest.raises(ValueError):
        Cron(expression="0 0 31 2 *").next_after(NOW)
    with pytest.raises(ValidationError):
        Interval(seconds=59)
    with pytest.raises(ValidationError):
        Once(at=datetime(2026, 12, 31))
    with pytest.raises(ValidationError):
        definition(payload={"data": "a" * 17000})


def test_crud_enable_disable(store):
    task = store.create(definition(), NOW)
    assert not task.enabled and task.next_run is None
    assert store.list() == [task]
    assert store.claim(NOW + 1000) is None
    with pytest.raises(TaskConflict):
        store.claim(NOW, task_id=task.id)
    task = store.set_enabled(task.id, True, NOW)
    assert task.next_run == NOW + 60
    edited = store.edit(task.id, definition().model_copy(update={"name": "Edited"}), NOW + 5)
    assert edited.definition.name == "Edited"
    assert edited.next_run == task.next_run
    edited = store.edit(task.id, definition(Interval(seconds=120)), NOW + 5)
    assert edited.next_run == NOW + 125
    assert store.set_enabled(task.id, False, NOW + 30).next_run is None
    assert store.next_due() is None
    store.delete(task.id)
    with pytest.raises(TaskNotFound):
        store.get(task.id)


def test_once_claim_and_recovery(store):
    task = store.create(definition(Once(at=datetime.fromtimestamp(NOW + 60, UTC))),
                        NOW, enabled=True)
    assert store.claim(NOW + 59) is None
    _, run = store.claim(NOW + 60)
    assert run.status == "running" and run.scheduled_at == NOW + 60
    assert not store.get(task.id).enabled
    assert store.get(task.id).next_run is None
    assert store.claim(NOW + 60) is None
    with pytest.raises(TaskConflict):
        store.delete(task.id)
    assert TaskStore(store.engine).recover(NOW + 61) == 1
    assert store.history(task.id)[0].status == "interrupted"
    assert store.claim(NOW + 500) is None
    with pytest.raises(TaskConflict):
        store.set_enabled(task.id, True, NOW + 500)


@pytest.mark.parametrize("policy,age,status", [
    ("skip", 61, "skipped"), ("skip", 60, "running"),
    ("run_once", 600, "running"), ("run_once", 86401, "skipped"),
])
def test_misfire_coalesces_and_preserves_cadence(store, policy, age, status):
    task = store.create(definition(misfire=policy), NOW, enabled=True)
    due = NOW + 60
    _, run = store.claim(due + age)
    assert run.status == status
    assert store.get(task.id).next_run == due + (age // 60 + 1) * 60
    assert store.claim(due + age) is None


def test_claim_is_atomic_and_manual_does_not_shift_schedule(store):
    task = store.create(definition(), NOW, enabled=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.claim(NOW + 60), range(4)))
    assert sum(item is not None for item in results) == 1
    _, run = next(item for item in results if item is not None)
    with pytest.raises(TaskConflict):
        store.claim(NOW + 61, task_id=task.id)
    store.finish(run.id, NOW + 61, "succeeded")
    _, manual = store.claim(NOW + 62, task_id=task.id)
    assert manual.scheduled_at is None
    assert store.get(task.id).next_run == NOW + 120
    store.set_enabled(task.id, False, NOW + 63)
    store.finish(manual.id, NOW + 64, "succeeded")
    assert store.next_due() is None


def test_history_is_bounded_and_deleted_with_task(store):
    task = store.create(definition(), NOW, enabled=True)
    for index in range(HISTORY_LIMIT + 5):
        _, run = store.claim(NOW + index, task_id=task.id)
        store.finish(run.id, NOW + index, "succeeded")
    history = store.history(task.id, limit=HISTORY_LIMIT)
    assert len(history) == HISTORY_LIMIT
    assert history[-1].started_at == NOW + 5
    store.delete(task.id)
    with store.engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM task_runs").scalar_one() == 0


def test_dispatch_outcomes(store):
    async def exercise():
        seen = []

        async def handler(task, run):
            seen.append((task.id, run.id))

        async def broken(task, run):
            raise RuntimeError("private payload")

        async def slow(task, run):
            await asyncio.sleep(60)

        scheduler = TaskScheduler(store, {"test.record": handler, "test.broken": broken,
                                           "test.slow": slow}, clock=lambda: NOW)
        for name, status in (("test.record", "succeeded"), ("test.broken", "failed"),
                             ("test.unknown", "failed"), ("test.slow", "timed_out")):
            task = store.create(definition(timeout_seconds=1).model_copy(update={"handler": name}),
                                NOW, enabled=True)
            run = await scheduler.run_one(task.id)
            assert run.status == status
            assert store.history(task.id)[0] == run
            assert "private payload" not in str(run)
        assert len(seen) == 1
    asyncio.run(exercise())


def test_loop_wakes_and_cancellation_is_recorded(store):
    async def exercise():
        entered = asyncio.Event()

        async def handler(task, run):
            entered.set()
            await asyncio.sleep(60)

        clock = [NOW]
        task = store.create(definition(), NOW, enabled=True)
        scheduler = TaskScheduler(store, {"test.record": handler}, clock=lambda: clock[0])
        worker = asyncio.create_task(scheduler.serve())
        await asyncio.sleep(0.05)
        clock[0] += 60
        scheduler.wake()
        await asyncio.wait_for(entered.wait(), 2)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
        assert store.history(task.id)[0].status == "interrupted"
        assert store.get(task.id).next_run == NOW + 120
    asyncio.run(exercise())


def test_completed_one_off_retention_preserves_recurring_and_failures(store):
    one = Once(at=datetime.fromtimestamp(NOW + 60, UTC))
    task = store.create(definition(one, retention_days=1), NOW, enabled=True)
    _, run = store.claim(NOW + 60)
    store.finish(run.id, NOW + 61, "succeeded")
    failed = store.create(definition(one, retention_days=1), NOW, enabled=True)
    _, failed_run = store.claim(NOW + 60)
    store.finish(failed_run.id, NOW + 61, "failed")
    recurring = store.create(definition(Interval(seconds=60), retention_days=1), NOW, enabled=True)
    assert store.cleanup_completed(NOW + 61 + 86399) == 0
    assert store.cleanup_completed(NOW + 61 + 86400) == 1
    with pytest.raises(TaskNotFound):
        store.get(task.id)
    assert store.get(recurring.id).enabled
    assert not store.get(failed.id).enabled
