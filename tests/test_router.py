from agent_router.adapters import MockAdapter, SlowMockAdapter
from agent_router.models import TaskStatus
from agent_router.router import Router
from agent_router.config import ProjectConfig, resolve_project_selection


def test_mock_provider_completes_task() -> None:
    router = Router()
    router.register_provider(MockAdapter(response="one two three"))
    task = router.start_task("make a plan", provider="mock")

    chunks = list(router.run_task(task.run_id))

    assert "one two three" == task.result
    assert task.status is TaskStatus.COMPLETED
    assert task.usage.total_tokens == 6
    assert any(event.type == "task.completed" for event in task.events)
    assert chunks[-1].usage is not None


def test_provider_exhaustion_pauses_without_switching() -> None:
    router = Router()
    router.register_provider(MockAdapter(exhausted=True))
    task = router.start_task("make a plan", provider="mock")

    list(router.run_task(task.run_id))

    assert task.status is TaskStatus.PROVIDER_EXHAUSTED
    assert task.result is None
    assert "quota exhausted" in (task.error or "")


def test_unknown_provider_is_rejected() -> None:
    router = Router()
    try:
        router.start_task("test", provider="missing")
    except ValueError as error:
        assert "unknown provider" in str(error)
    else:
        raise AssertionError("unknown provider should be rejected")


def test_role_selection_uses_role_then_project_defaults() -> None:
    config = ProjectConfig(
        project_id="demo", root=".", default_provider="mock", default_model="mock-default",
        roles={"review": {"provider": "review-provider", "model": "review-model"}},
    )
    assert resolve_project_selection(config, role="review", provider=None, model=None) == ("review-provider", "review-model")
    assert resolve_project_selection(config, role="develop", provider=None, model=None) == ("mock", "mock-default")
    assert resolve_project_selection(config, role="review", provider="explicit", model=None) == ("explicit", "mock-default")


def test_pause_resume_and_cancel_control_task() -> None:
    router = Router()
    router.register_provider(MockAdapter(response="one two three"))
    task = router.start_task("test", provider="mock")
    paused = router.pause_task(task.run_id)
    assert paused.status is TaskStatus.PAUSED
    resumed = router.resume_task(task.run_id)
    assert resumed.status is TaskStatus.QUEUED
    cancelled = router.cancel_task(task.run_id)
    assert cancelled.status is TaskStatus.CANCELLED


def test_slow_mock_can_be_used_for_control_tests() -> None:
    router = Router()
    router.register_provider(SlowMockAdapter(response="one two", delay_seconds=0))
    task = router.start_task("test", provider="mock-slow", model="mock-slow")
    list(router.run_task(task.run_id))
    assert task.status is TaskStatus.COMPLETED

