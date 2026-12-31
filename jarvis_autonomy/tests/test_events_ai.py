"""State event queue, permissions and AI Task dispatch coverage."""
import asyncio
import time

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from jarvis_api.database import initialize_database, make_engine
from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from jarvis_api.tasks.dispatch import PromptDispatch
from jarvis_api.tasks.models import StateEvent, StateTrigger, TaskDefinition
from jarvis_api.tasks.store import TaskStore
from jarvis_api.tasks.service import TaskInput
from jarvis_api.panel import PanelActor

NOW = 1_800_000_000
ENTITY = "binary_sensor.front_door"


@pytest.fixture
def store(tmp_path):
    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    yield TaskStore(engine)
    engine.dispose()


def event(now, old="off", new="on", entity=ENTITY):
    return StateEvent(entity_id=entity, old_state=old, new_state=new, occurred_at=now)


def schedule():
    return StateTrigger(entity_id=ENTITY, from_state="off", to_state="on", cooldown_seconds=120)


def task_definition():
    return TaskDefinition(name="Door alert", handler="ha.prompt", schedule=schedule(),
                          payload={"prompt": "Door opened", "use_default_ai_task": True})


def test_state_trigger_validation_and_cooldown(store):
    with pytest.raises(ValidationError):
        StateTrigger(entity_id=ENTITY)
    task = store.create(task_definition(), NOW)
    assert store.queue_state_event(event(NOW), NOW) == 0
    task = store.set_enabled(task.id, True, NOW)
    assert task.enabled and task.next_run is None
    assert store.queue_state_event(event(NOW, new="off"), NOW) == 0
    assert store.queue_state_event(event(NOW - 31), NOW) == 0
    assert store.queue_state_event(event(NOW, entity="binary_sensor.other"), NOW) == 0
    assert store.queue_state_event(event(NOW), NOW) == 1
    assert store.queue_state_event(event(NOW + 1), NOW + 1) == 0
    claimed, run = store.claim(NOW)
    assert claimed.id == task.id
    assert run.scheduled_at == NOW
    assert store.get(task.id).enabled
    assert store.get(task.id).next_run is None
    store.finish(run.id, NOW + 1, "succeeded")
    assert store.queue_state_event(event(NOW + 119), NOW + 119) == 0
    assert store.queue_state_event(event(NOW + 120), NOW + 120) == 1
    store.recover(NOW + 121)
    assert store.get(task.id).next_run is None


def test_expired_state_event_never_runs(store):
    task = store.create(task_definition(), NOW, enabled=True)
    assert store.queue_state_event(event(NOW), NOW) == 1
    _, run = store.claim(NOW + 61)
    assert run.status == "skipped"
    assert store.get(task.id).enabled


def test_event_endpoint_is_native_only_and_approved(tmp_path):
    token = "t" * 43
    app = create_app(Settings(data_dir=tmp_path, task_token=token))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        headers = {"Authorization": f"Bearer {token}", "X-Jarvis-Instance": app.state.instance_id}
        panel = {"X-Remote-User-Id": "user-a", "X-Jarvis-Panel": "1"}
        payload = event(int(time.time())).model_dump()
        assert client.post("/api/v1/tasks/events", headers=panel, json=payload).status_code == 403
        path = "/api/v1/bridge/tasks/events"
        assert client.post(path, headers=headers, json=payload).status_code == 403
        assert client.put("/api/v1/bridge/dispatch/targets", headers=headers,
                          json={"event_entities": [ENTITY]}).status_code == 204
        assert client.post(path, headers=headers, json=payload).json() == {"queued": 0}
        assert client.post(path, headers=headers, json={**payload, "entity_id": "light.unapproved"}).status_code == 403
        definition = {"name": "Door event", "schedule": schedule().model_dump(), "prompt": "Door opened",
                      "use_default_ai_task": True}
        task = client.post("/api/v1/tasks", headers=panel, json=definition)
        assert task.status_code == 201
        assert task.json()["definition"]["payload"]["use_default_ai_task"] is True
        watch = "/api/v1/bridge/tasks/event-entities"
        assert client.get("/api/v1/tasks/event-entities", headers=panel).status_code == 403
        assert client.get(watch, headers=headers).json() == {"entity_ids": []}
        enable = "/api/v1/tasks/" + task.json()["id"] + "/enabled"
        assert client.patch(enable, headers=panel, json={"enabled": True}).status_code == 200
        assert client.get(watch, headers=headers).json() == {"entity_ids": [ENTITY]}
        # Revocation leaves the task intact but rejects events and new tasks.
        assert client.put("/api/v1/bridge/dispatch/targets", headers=headers,
                          json={"event_entities": []}).status_code == 204
        assert client.post(path, headers=headers, json=payload).status_code == 403
        assert client.post("/api/v1/tasks", headers=panel, json=definition).status_code == 409
        assert client.get("/api/v1/tasks/" + task.json()["id"], headers=panel).json()["enabled"]
        assert client.patch(enable, headers=panel, json={"enabled": False}).status_code == 200
        assert client.get(watch, headers=headers).json() == {"entity_ids": []}


def test_ai_task_dispatch_keeps_default_and_event_entity():
    async def exercise():
        from jarvis_api.tasks.models import Task, Run
        definition = task_definition()
        task = Task(id="task", definition=definition, enabled=True, next_run=NOW,
                    created_at=NOW, updated_at=NOW)
        run = Run(id="run", task_id="task", scheduled_at=NOW, started_at=NOW,
                  finished_at=None, status="running", detail=None)
        dispatcher = PromptDispatch(True)
        future = asyncio.create_task(dispatcher.execute(task, run))
        await asyncio.sleep(0)
        job = dispatcher.take()
        assert job.use_default_ai_task and job.event_entity == ENTITY and job.target is None
        future.cancel()
        with pytest.raises(asyncio.CancelledError):
            await future
    asyncio.run(exercise())


def test_numeric_threshold_crossing_is_finite_and_exclusive(store):
    sensor = "sensor.room_temperature"
    threshold = StateTrigger(entity_id=sensor, above=27.0, below=35.0)
    assert threshold.matches(event(NOW, old="27", new="27.01", entity=sensor))
    assert threshold.matches(event(NOW, old="35", new="34", entity=sensor))
    for old, new in [("28", "30"), ("26", "27"), ("26", "35"), ("28", "35"),
                     ("unknown", "28"), ("unavailable", "28"), ("NaN", "28"),
                     ("1e999", "28"), ("28", "1e999"), ("0x10", "28")]:
        assert not threshold.matches(event(NOW, old=old, new=new, entity=sensor))
    down = StateTrigger(entity_id=sensor, below=10)
    assert down.matches(event(NOW, old="10", new="9.9", entity=sensor))
    assert not down.matches(event(NOW, old="9", new="8", entity=sensor))
    for kwargs in ({"above": 1, "below": 1}, {"above": 10, "below": 3},
                   {"above": float("nan")}, {"below": float("inf")},
                   {"above": "1"}, {"above": 1, "to_state": "on"}):
        with pytest.raises(ValidationError):
            StateTrigger(entity_id=sensor, **kwargs)
    definition = TaskDefinition(name="Hot room", handler="system.record", schedule=threshold)
    task = store.create(definition, NOW, enabled=True)
    assert store.queue_state_event(event(NOW, old="unknown", new="28", entity=sensor), NOW) == 0
    assert store.queue_state_event(event(NOW, old="27", new="28", entity=sensor), NOW) == 1
    claimed, _ = store.claim(NOW)
    assert claimed.id == task.id
