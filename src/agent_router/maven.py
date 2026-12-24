"""Offline, single-module Surefire verification for explicitly approved projects."""

import os
from pathlib import Path
import re
import signal
import subprocess
import time
from uuid import uuid4
import xml.etree.ElementTree as ET


def diagnostics(root: Path) -> dict:
    if not (root / "pom.xml").is_file():
        return {"pom_found": False}
    try:
        validate(root, "Test")
    except (ValueError, OSError, RuntimeError):
        found = False
    else:
        found = True
    return {"pom_found": True, "launcher_found": found,
            "java_home_set": bool(os.environ.get("JAVA_HOME")),
            "dependencies_checked": False}


def validate(root: Path, test: str) -> Path:
    if not isinstance(test, str) or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", test, re.ASCII):
        raise ValueError("verify_maven requires one fully qualified test class")
    pom = root / "pom.xml"
    if not pom.is_file() or pom.resolve() != pom:
        raise ValueError("verify_maven requires a local pom.xml at the project root")
    home = Path(os.environ.get("MAVEN_HOME") or os.environ.get("M2_HOME") or ".")
    exe = home / "bin" / ("mvn.cmd" if os.name == "nt" else "mvn")
    if (not home.is_absolute() or not exe.is_file() or exe.is_relative_to(root)
            or exe.resolve().is_relative_to(root)):
        raise ValueError("set MAVEN_HOME to a Maven installation outside the project")
    return exe.resolve()


def _counts(report: Path, test: str, suffix: str) -> dict:
    if report.resolve() != report or not report.is_file():
        return {}
    with report.open("rb") as stream:
        data = stream.read(2_000_001)
    if len(data) > 2_000_000 or b"<!DOCTYPE" in data or b"\0" in data:
        return {}
    suite = ET.fromstring(data)
    if suite.tag != "testsuite" or suite.get("name") not in (test, f"{test}({suffix})"):
        return {}
    cases = suite.findall("testcase")
    counts = {"tests_run": len(cases)}
    if int(suite.get("tests", "-1")) != len(cases):
        return {}
    for field, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
        counts[field] = sum(case.find(tag) is not None for case in cases)
        if counts[field] != int(suite.get(field, "-1")):
            return {}
    return counts


def verify(root: str, test: str) -> dict:
    started = time.monotonic()
    result = dict(runner="maven", module=test, status="error", exit_code=None)
    suffix = "ar" + uuid4().hex[:16]
    base = Path(root)
    try:
        exe = validate(base, test)
        report = base / "target" / "surefire-reports" / f"TEST-{test}-{suffix}.xml"
        if report.resolve() != report or report.exists():
            raise ValueError("unsafe report path")
        cmd = [str(exe), "-o", "-B", "-q", "-ntp", "-N", f"-Dtest={test}",
               "-DfailIfNoTests=true", f"-Dsurefire.reportNameSuffix={suffix}", "test"]
        proc = subprocess.Popen(cmd, cwd=base, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
        try:
            result["exit_code"] = proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                                "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=10)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)
            result["status"] = "timeout"
        else:
            counts = _counts(report, test, suffix)
            result.update(counts)
            if result["exit_code"] or counts.get("failures") or counts.get("errors"):
                result["status"] = "failed"
            elif not counts:
                result["status"] = "incomplete"
            elif counts["tests_run"] <= counts["skipped"]:
                result["status"] = "no_tests"
            else:
                result["status"] = "passed"
    except (ValueError, OSError, RuntimeError, ET.ParseError, subprocess.TimeoutExpired):
        pass
    result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    return result
