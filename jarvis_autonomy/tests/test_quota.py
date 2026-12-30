from uuid import uuid4
import pytest
from jarvis_api.database import initialize_database, make_engine
from jarvis_api.quota import reserve_dispatch
from jarvis_api.tasks.store import TaskConflict, TaskStore


def test_quota_survives_restart_and_expiry(tmp_path):
    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    store = TaskStore(engine)
    reserve_dispatch(store, str(uuid4()), 1, now=100)
    with pytest.raises(TaskConflict):
        reserve_dispatch(store, str(uuid4()), 1, now=101)
    engine.dispose()
    engine = make_engine(tmp_path / "jarvis.db")
    store = TaskStore(engine)
    with pytest.raises(TaskConflict):
        reserve_dispatch(store, str(uuid4()), 1, now=86499)
    reserve_dispatch(store, str(uuid4()), 1, now=86500)
    with pytest.raises(TaskConflict):
        reserve_dispatch(store, str(uuid4()), 0, now=100000)
    engine.dispose()
