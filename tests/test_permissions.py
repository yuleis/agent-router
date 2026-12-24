from agent_router.permissions import PermissionAction, PermissionMode, PermissionPolicy


def test_plan_mode_is_read_only() -> None:
    policy = PermissionPolicy()

    decision = policy.decide(PermissionMode.PLAN, PermissionAction.FILE_WRITE)

    assert decision.allowed is False
    assert decision.requires_confirmation is False


def test_develop_mode_confirms_file_writes() -> None:
    policy = PermissionPolicy()

    decision = policy.decide("develop", "filesystem.write")

    assert decision.allowed is True
    assert decision.requires_confirmation is True


def test_git_push_is_blocked_by_default() -> None:
    policy = PermissionPolicy()

    decision = policy.decide("develop", PermissionAction.GIT_PUSH)

    assert decision.allowed is False
    assert decision.requires_confirmation is True
