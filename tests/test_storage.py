from agent_router.adapters import MockAdapter
from agent_router.config import load_project_config
from agent_router.router import Router
from agent_router.storage import TaskStore


def test_task_and_events_are_persisted(tmp_path) -> None:
    store = TaskStore(tmp_path / "router.db")
    router = Router(store=store)
    router.register_provider(MockAdapter(response="persisted result"))
    task = router.start_task("persist this", provider="mock")
    list(router.run_task(task.run_id))

    restored = store.get_task(task.run_id)
    assert restored is not None
    assert restored.result == "persisted result"
    assert restored.status.value == "completed"
    assert any(event.type == "task.completed" for event in restored.events)


def test_router_can_reload_task_after_restart(tmp_path) -> None:
    store = TaskStore(tmp_path / "router.db")
    first_router = Router(store=store)
    first_router.register_provider(MockAdapter(response="saved"))
    task = first_router.start_task("save this", provider="mock")
    list(first_router.run_task(task.run_id))

    second_router = Router(store=TaskStore(tmp_path / "router.db"))
    restored = second_router.status(task.run_id)

    assert restored.result == "saved"
    assert restored.status.value == "completed"


def test_project_config_loads_without_secrets(tmp_path) -> None:
    config_path = tmp_path / "project.json"
    config_path.write_text(
        '{"project_id":"demo","root":".","default_provider":"mock","allowed_providers":["mock"]}',
        encoding="utf-8",
    )

    config = load_project_config(config_path)

    assert config.project_id == "demo"
    assert config.allowed_providers == ["mock"]

