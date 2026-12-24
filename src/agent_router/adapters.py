"""Provider adapter contracts and model-provider implementations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil
from hashlib import sha256
from uuid import uuid4
from urllib.parse import urlsplit
from typing import Iterator, Protocol
import json
import os
import shutil
import subprocess
import time
import re
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .models import ContextPackage, Usage


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    streaming: bool = False
    tools: bool = False
    pause: bool = False
    cancel: bool = False
    resume: bool = False
    usage: bool = False


@dataclass(frozen=True, slots=True)
class ProviderChunk:
    text: str = ""
    usage: Usage | None = None
    event_type: str = "output"
    data: dict[str, object] | None = None


class ProviderAdapter(Protocol):
    name: str
    capabilities: ProviderCapabilities

    def list_models(self) -> list[str]: ...

    kind: str

    def stream(
        self,
        prompt: str,
        model: str | None = None,
        context: ContextPackage | None = None,
    ) -> Iterator[ProviderChunk]: ...


class MockAdapter:
    """Deterministic adapter used before a real provider is selected."""

    name = "mock"
    kind = "mock"
    capabilities = ProviderCapabilities(streaming=True, usage=True, cancel=True)

    def __init__(self, response: str | None = None, *, exhausted: bool = False) -> None:
        self.response = response or "Mock provider completed the task."
        self.exhausted = exhausted

    def list_models(self) -> list[str]:
        return ["mock-default"]

    def stream(self, prompt: str, model: str | None = None, context: ContextPackage | None = None) -> Iterator[ProviderChunk]:
        if self.exhausted:
            raise ProviderExhaustedError("mock provider quota exhausted")
        words = self.response.split(" ")
        for index, word in enumerate(words):
            suffix = " " if index < len(words) - 1 else ""
            yield ProviderChunk(text=word + suffix)
        input_tokens = max(1, len(prompt.split()))
        output_tokens = max(1, len(words))
        yield ProviderChunk(
            usage=Usage(input_tokens, output_tokens, input_tokens + output_tokens)
        )


class SlowMockAdapter(MockAdapter):
    """Deterministic slow provider used to exercise task controls locally."""

    name = "mock-slow"

    def list_models(self) -> list[str]:
        return ["mock-slow"]

    def __init__(self, response: str = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty twenty-one twenty-two twenty-three twenty-four twenty-five twenty-six twenty-seven twenty-eight twenty-nine thirty thirty-one thirty-two thirty-three thirty-four thirty-five thirty-six thirty-seven thirty-eight thirty-nine forty forty-one forty-two forty-three forty-four forty-five forty-six forty-seven forty-eight forty-nine fifty fifty-one fifty-two fifty-three fifty-four fifty-five fifty-six fifty-seven fifty-eight fifty-nine sixty", delay_seconds: float = 1.0) -> None:
        super().__init__(response=response)
        self.delay_seconds = delay_seconds

    def stream(self, prompt: str, model: str | None = None, context: ContextPackage | None = None) -> Iterator[ProviderChunk]:
        words = self.response.split(" ")
        for index, word in enumerate(words):
            time.sleep(self.delay_seconds)
            suffix = " " if index < len(words) - 1 else ""
            yield ProviderChunk(text=word + suffix)
        input_tokens = max(1, len(prompt.split()))
        output_tokens = max(1, len(words))
        yield ProviderChunk(usage=Usage(input_tokens, output_tokens, input_tokens + output_tokens))


class OpenAICompatibleAdapter:
    """Adapter for providers exposing ``/chat/completions``."""

    def __init__(
        self,
        provider_id: str,
        base_url: str,
        api_key: str | None,
        models: list[str],
        default_model: str | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self.name = provider_id
        self.kind = "api_model"
        self.base_url = base_url.rstrip("/")
        endpoint = urlsplit(self.base_url)
        self.opencode_go = endpoint.hostname == "opencode.ai" and endpoint.path.startswith(
            ("/inference/go/", "/zen/go/")
        )
        self.api_key = api_key
        self._models = list(models)
        self.default_model = default_model or (self._models[0] if self._models else None)
        self.timeout_seconds = timeout_seconds
        self.capabilities = ProviderCapabilities(streaming=True, usage=True, cancel=False)

    def list_models(self) -> list[str]:
        return list(self._models)

    def supports_glm_effort(self, model: str | None) -> bool:
        endpoint = urlsplit(self.base_url)
        return (endpoint.scheme == "https" and endpoint.hostname == "open.bigmodel.cn"
                and endpoint.path in ("/api/paas/v4", "/api/coding/paas/v4")
                and (model or self.default_model) in ("glm-5.4", "glm-5.3"))

    def stream(self, prompt: str, model: str | None = None, context: ContextPackage | None = None,
               *, reasoning_effort: str | None = None) -> Iterator[ProviderChunk]:
        selected_model = model or self.default_model or (self._models[0] if self._models else None)
        if not selected_model:
            raise ValueError(f"provider {self.name} has no configured model")
        effective_prompt = _prompt_with_context(prompt, context)
        body = {
            "model": selected_model,
            "messages": [{"role": "user", "content": effective_prompt}],
            "stream": True,
        }
        if reasoning_effort is not None:
            if not self.supports_glm_effort(selected_model) or reasoning_effort not in ("low", "high", "max"):
                raise ValueError("unsupported reasoning effort")
            body["reasoning_effort"] = reasoning_effort
        payload = json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream, application/json"}
        if self.opencode_go:
            session = context.source_session_id if context else None
            if context:
                session = session or context.extra.get("workflow_id")
            root = context.project_root if context else None
            identity = f"{self.name}:{root or ''}:{session or uuid4().hex}"
            headers["User-Agent"] = "agent-router/0.1.0"
            headers["x-opencode-session"] = "ses_" + sha256(identity.encode()).hexdigest()[:32]
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(f"{self.base_url}/chat/completions", data=payload, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                content_type = response.headers.get("Content-Type", "")
                if "text/event-stream" in content_type:
                    yield from self._stream_sse(response, effective_prompt)
                else:
                    body = json.loads(response.read().decode("utf-8"))
                    yield from self._json_result(body, effective_prompt)
        except HTTPError as exc:
            if exc.code in (402, 429):
                wait = _retry_after((exc.headers or {}).get("Retry-After"))
                exc.close()
                raise ProviderExhaustedError(
                    f"provider {self.name} HTTP {exc.code}: quota or rate limit",
                    http_status=exc.code, retry_after_seconds=wait) from exc
            detail = exc.read().decode("utf-8", errors="replace")
            if self.api_key:
                detail = detail.replace(self.api_key, "[redacted]")
            raise RuntimeError(f"provider {self.name} HTTP {exc.code}: {detail[:1000]}") from exc
        except URLError as exc:
            raise RuntimeError(f"provider {self.name} connection failed: {exc.reason}") from exc

    def _stream_sse(self, response, prompt: str) -> Iterator[ProviderChunk]:
        usage = {}
        finished = False
        for raw_line in response:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            item = json.loads(data)
            if item.get("error"):
                _check_provider_limit(item["error"], self.name)
                raise RuntimeError(f"provider {self.name} reported a stream error")
            choices = item.get("choices") or []
            delta = choices[0].get("delta", {}) if choices else {}
            text = delta.get("content", "") or ""
            if choices and choices[0].get("finish_reason"):
                _check_finish(choices[0]["finish_reason"])
                finished = True
            usage.update(item.get("usage") or {})
            if text:
                yield ProviderChunk(text=text)
        if usage:
            yield ProviderChunk(usage=_api_usage(usage))
        if not finished:
            raise RuntimeError(f"provider {self.name} stream ended before completion")

    def _json_result(self, body: dict, prompt: str) -> Iterator[ProviderChunk]:
        if body.get("error"):
            _check_provider_limit(body["error"], self.name)
            raise RuntimeError(f"provider {self.name} reported a response error")
        choices = body.get("choices") or []
        if not choices:
            raise RuntimeError(f"provider {self.name} returned no choices")
        message = choices[0].get("message", {})
        _check_finish(choices[0].get("finish_reason"))
        text = message.get("content", "") or ""
        if text:
            yield ProviderChunk(text=text)
        usage = body.get("usage") or {}
        if usage:
            yield ProviderChunk(usage=_api_usage(usage))


def _api_usage(usage: dict) -> Usage:
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    return Usage(usage.get("prompt_tokens"), usage.get("completion_tokens"), usage.get("total_tokens"),
                 cached_input_tokens=cached).normalized()


def _check_finish(reason):
    if reason in ("length", "content_filter", "tool_calls", "function_call", "error"):
        raise RuntimeError(f"incomplete model response ({reason})")


def _retry_after(value: str | None) -> int | None:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,9}", value):
        return int(value)
    try:
        delta = parsedate_to_datetime(value) - datetime.now(timezone.utc)
        return max(0, ceil(delta.total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return None


def _check_provider_limit(error, provider: str) -> None:
    if isinstance(error, dict) and any(
        str(error.get(k)).lower() in {"402", "429", "insufficient_quota", "rate_limit_exceeded",
                                      "rate_limit_error", "quota_exceeded"}
        for k in ("code", "type", "status")
    ):
        raise ProviderExhaustedError(f"provider {provider}: quota or rate limit")


class ProviderExhaustedError(RuntimeError):
    """Only propagate safe retry hints, never the response body."""

    def __init__(self, message: str, *, http_status=None, retry_after_seconds=None):
        super().__init__(message)
        self.details = {key: value for key, value in {
            "http_status": http_status, "retry_after_seconds": retry_after_seconds,
        }.items() if value is not None}


class CodexCliAdapter:
    """Run the local Codex harness through ``codex exec``.

    This adapter deliberately delegates context, project rules, sandbox and
    authentication to the local Codex runtime. Router sends a handoff package
    as the task prompt and records the resulting session identifier when one
    is reported by Codex.
    """

    kind = "agent_runtime"

    def __init__(
        self,
        provider_id: str = "codex-local",
        command: str = "codex",
        models: list[str] | None = None,
        default_model: str | None = None,
        cwd: str | None = None,
        timeout_seconds: float = 3600.0,
        windows_sandbox: str | None = None,
    ) -> None:
        if windows_sandbox not in (None, "elevated", "mxc", "unelevated"):
            raise ValueError("unsupported Codex Windows sandbox")
        self.windows_sandbox = windows_sandbox
        self.name = provider_id
        self.command = command
        self._models = list(models or [])
        self.default_model = default_model or (self._models[0] if self._models else None)
        self.cwd = cwd
        self.timeout_seconds = timeout_seconds
        self.capabilities = ProviderCapabilities(
            streaming=False, tools=True, cancel=True, resume=True, usage=True
        )

    def list_models(self) -> list[str]:
        return list(self._models)

    def stream(
        self,
        prompt: str,
        model: str | None = None,
        context: ContextPackage | None = None,
    ) -> Iterator[ProviderChunk]:
        yield from self.execute(prompt, model, context)

    def execute(
        self, prompt: str, model: str | None, context: ContextPackage | None, *,
        session_id: str | None = None, allow_write: bool = False,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> Iterator[ProviderChunk]:
        selected_model = model or self.default_model
        if selected_model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*", selected_model):
            raise ValueError("invalid Codex model")
        if session_id and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", session_id):
            raise ValueError("invalid Codex session id")
        effective_prompt = _prompt_with_context(prompt, context)
        command_name = self.command
        resolved_command = shutil.which(command_name) or command_name
        command_prefix: list[str] = []
        if os.name == "nt" and str(resolved_command).lower().endswith(".ps1"):
            command_prefix = ["powershell", "-NoProfile", "-File"]
        sandbox = "workspace-write" if allow_write else "read-only"
        command = command_prefix + [resolved_command, "exec", "--json", "--skip-git-repo-check",
                                    "--sandbox", sandbox]
        if os.name == "nt" and self.windows_sandbox:
            command.extend(["-c", f"windows.sandbox={self.windows_sandbox}"])
        if selected_model:
            command.extend(["--model", selected_model])
        if session_id:
            command.extend(["resume", session_id])
        command.append("-")
        cwd = Path(self.cwd or ".").resolve()
        child_env = os.environ.copy()
        if os.name == "nt" and Path(resolved_command).name.lower() in {"codex.cmd", "codex.ps1"}:
            # Standalone npm shims have no packaged Codex Desktop identity.
            child_env.pop("CODEX_WINDOWS_REGISTERED_CORE", None)
        if cancelled():
            return
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=child_env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=os.name != "nt",
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"Codex CLI not found: {self.command}. Install Codex and run codex login."
            ) from exc
        deadline = time.monotonic() + self.timeout_seconds
        try:
            data = effective_prompt
            while True:
                if cancelled():
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Codex CLI timed out")
                try:
                    stdout, stderr = process.communicate(data, timeout=min(0.5, remaining))
                    break
                except subprocess.TimeoutExpired:
                    data = None
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                                   capture_output=True, check=False)
                else:
                    import signal
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                if process.poll() is None:
                    process.kill()
                process.communicate()
        final = ""
        completed = False
        failure = ""
        counts = {"commands": 0, "mcp_calls": 0, "file_changes": 0}
        for line in stdout.splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "thread.started":
                yield ProviderChunk(event_type="session", data={"session_id": event["thread_id"]})
            elif kind == "item.completed":
                item = event.get("item", {})
                counter = {"command_execution":"commands", "mcp_tool_call":"mcp_calls",
                           "file_change":"file_changes"}.get(item.get("type"))
                if counter:
                    counts[counter] += 1
                if counter == "commands":
                    output = item.get("aggregated_output")
                    if isinstance(output, str):
                        counts["commands_with_output_stats"] = counts.get("commands_with_output_stats", 0) + 1
                        counts["command_output_chars"] = counts.get("command_output_chars", 0) + len(output)
                        counts["largest_command_output_chars"] = max(counts.get("largest_command_output_chars", 0), len(output))
                if item.get("type") == "agent_message":
                    final = item.get("text", "")
            elif kind == "turn.completed":
                completed = True
                usage = event.get("usage") or {}
                yield ProviderChunk(event_type="runtime.stats", data=counts.copy(),
                                    usage=Usage(usage.get("input_tokens"), usage.get("output_tokens"),
                                              cached_input_tokens=usage.get("cached_input_tokens")).normalized())
            elif kind == "turn.failed":
                failure = str(event.get("error") or "turn failed")
            elif kind == "error" and not completed:
                stderr += " " + str(event.get("message", ""))
        if process.returncode or failure or not completed or not final.strip():
            detail = (failure + stderr).lower()
            if any(term in detail for term in ("quota", "usage limit", "rate limit", "429")):
                raise ProviderExhaustedError("Codex quota or rate limit reached")
            if any(term in detail for term in ("login", "sign in", "unauthorized", "401", "authentication")):
                raise RuntimeError("Codex authentication failed. Check codex login status.")
            raise RuntimeError(f"Codex CLI failed or incomplete (exit {process.returncode}). Check CLI configuration.")
        yield ProviderChunk(text=final)


def _prompt_with_context(prompt: str, context: ContextPackage | None) -> str:
    if context is None:
        return prompt
    if context.request == prompt:
        from dataclasses import replace
        context = replace(context, request="")
    rendered = context.render()
    if not rendered:
        return prompt
    return f"{prompt}\n\n# Agent Router handoff context\n{rendered}"

