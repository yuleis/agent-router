import os
from unittest.mock import patch

import pytest

from agent_router import maven


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "maven"
    (home/"bin").mkdir(parents=True)
    (home/"bin"/("mvn.cmd" if os.name == "nt" else "mvn")).touch()
    monkeypatch.setenv("MAVEN_HOME", str(home))
    root = tmp_path/"shop"
    (root/"target/surefire-reports").mkdir(parents=True)
    (root/"pom.xml").write_text("<project/>")
    return root


@pytest.mark.parametrize("name", ["", "Bad -X", "a.b;whoami", "../Other", "a.*", "-DskipTests", None])
def test_maven_rejects_options(project, name):
    with pytest.raises(ValueError):
        maven.validate(project, name)


def test_maven_diagnostics(project, monkeypatch):
    assert maven.diagnostics(project)["launcher_found"]
    monkeypatch.delenv("MAVEN_HOME")
    monkeypatch.delenv("M2_HOME", raising=False)
    assert not maven.diagnostics(project)["launcher_found"]
    assert maven.diagnostics(project.parent) == {"pom_found": False}


@pytest.mark.parametrize("kind,expected", [
    ("valid","passed"), ("stale","incomplete"), ("wrong","incomplete"), ("skipped","no_tests"),
    ("failed","failed"), ("empty","no_tests"), ("inconsistent","incomplete"), ("bad_exit","failed"),
])
def test_fresh_report_only(project, kind, expected):
    reports = project/"target/surefire-reports"
    (reports/"TEST-lab.CheckoutTest.xml").write_text('<testsuite name="lab.CheckoutTest"/>')
    def launch(cmd, **kwargs):
        assert kwargs["cwd"] == project and "-o" in cmd and "-N" in cmd
        assert "-Dtest=lab.CheckoutTest" in cmd
        suffix = next(v.split("=")[1] for v in cmd if v.startswith("-Dsurefire.reportNameSuffix="))
        name = "other" if kind == "wrong" else "lab.CheckoutTest"
        skipped, failed = int(kind == "skipped"), int(kind == "failed")
        case = "<skipped/>" if skipped else "<failure/>" if failed else ""
        tests = 0 if kind == "empty" else 2 if kind == "inconsistent" else 1
        body = f"<testcase>{case}</testcase>" if tests else ""
        if kind != "stale":
            (reports/f"TEST-lab.CheckoutTest-{suffix}.xml").write_text(
                f'<testsuite name="{name}({suffix})" tests="{tests}" failures="{failed}" '
                f'errors="0" skipped="{skipped}">{body}</testsuite>')
        class Done:
            def wait(self, timeout):
                assert timeout == 120
                return int(kind == "bad_exit")
        return Done()
    with patch.object(maven.subprocess, "Popen", side_effect=launch):
        result = maven.verify(str(project), "lab.CheckoutTest")
    assert result["status"] == expected
