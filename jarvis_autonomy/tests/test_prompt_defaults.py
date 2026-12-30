"""Prompt legacy default data is ignored; caller variables remain bounded."""
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from jarvis_api.database import initialize_database, make_engine
from jarvis_api.prompts.models import CreatePrompt, UpdatePrompt
from jarvis_api.prompts.store import PromptStore
from jarvis_api.tasks.store import TaskConflict, TaskStore

BODY = {"slug": "greeting", "name": "Greeting", "template": "Hello {{ variables.name }}", "mcp_enabled": True}


@pytest.fixture
def prompts(tmp_path):
    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users(id,display_name) VALUES('admin','Admin')"))
    yield PromptStore(TaskStore(engine))
    engine.dispose()


def test_prompt_legacy_defaults_ignored_in_reads_renders_and_revisions(prompts):
    prompts.create(CreatePrompt(**BODY), "admin")
    # Simulate an existing database from a version supporting saved defaults.
    with prompts.store._write() as conn:
        for table in ("prompts", "prompt_revisions"):
            conn.execute(text(f"UPDATE {table} SET default_variables=:data WHERE slug=:slug"),
                         {"data": '{"name":"Old","city":"Andradas"}', "slug": "greeting"})
    prompt = prompts.get("greeting")
    assert "default_variables" not in prompt.model_dump()
    assert prompts.render_input("greeting").variables == {}
    assert prompts.render_input("greeting", {"name": "Caller"}).variables == {"name": "Caller"}
    assert prompts.render_input("greeting", {"raw": "{{ 1 + 1 }}"}, mcp_only=True).variables == {"raw": "{{ 1 + 1 }}"}
    assert "default_variables" not in prompts.revisions("greeting")[0].model_dump()
    update = {key: val for key, val in BODY.items() if key != "slug"}
    prompts.update("greeting", UpdatePrompt(**{**update, "revision": 1, "mcp_enabled": False}), "admin")
    assert [item.revision for item in prompts.revisions("greeting")] == [2, 1]
    assert prompts.render_input("greeting", {"name": "Scheduled"}).variables == {"name": "Scheduled"}
    with pytest.raises(TaskConflict):
        prompts.render_input("greeting", mcp_only=True)


def test_prompt_default_fields_removed_and_caller_limits_remain(prompts):
    with pytest.raises(ValidationError):
        CreatePrompt(**BODY, default_variables={"name": "Legacy"})
    prompts.create(CreatePrompt(**BODY), "admin")
    with pytest.raises(ValidationError):
        prompts.render_input("greeting", {"large": "x" * 4100})
    with pytest.raises(ValidationError):
        prompts.render_input("greeting", {str(i): i for i in range(33)})
