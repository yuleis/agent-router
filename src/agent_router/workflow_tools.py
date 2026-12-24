"""MCP definitions shared by the local workflow tools."""

from concurrent.futures import Future
from threading import Thread

from .workflow import WorkflowEngine
from .router import Router


def tool(name, description, required, **properties):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "required": required, "properties": properties}}


TEXT = {"type": "string"}
STRINGS = {"type": "array", "items": TEXT}
WORKFLOW_TOOLS = [
    tool("agent_workflow_followup", "Create a local bugfix or discussion from completed research. No execution or inherited grants. Use only sanitized observations, never full output.",
         ["workflow_id", "revision", "kind", "request", "summary", "relevant_files"],
         workflow_id=TEXT, revision={"type":"integer"}, kind={"type":"string", "enum":["bugfix","discuss"]},
         request={"type":"string","description":"Task goal, acceptance criteria and lasting restrictions. Keep host-only draft and approval steps separate."},
         summary={"type":"string","maxLength":1200},
         relevant_files={**STRINGS, "maxItems":32},
         rechecked_files={**STRINGS, "maxItems":32, "description":"Only modified or unverified paths after host reread and summary update."}),
    tool("agent_workflow_progress", "Read compact progress, last event and cumulative usage without artifacts.",
         ["workflow_id"], workflow_id=TEXT),
    tool("agent_workflow_history", "Recent workflows in current project. Search by request or parent workflow ID.",
         [], query=TEXT, limit={"type":"integer","minimum":1,"maximum":50}),
    tool("agent_workflow_change", "Create a linked change draft. Does not edit or cancel the original.",
         ["workflow_id","revision","request","reason"], workflow_id=TEXT, revision={"type":"integer"},
         request=TEXT, reason=TEXT, source=TEXT, context={"type":"object"},
         previous_requirement={"type":"string", "maxLength":1200, "description":"Local-only sanitized summary of the old effective rule, including confirmed decisions. Omit if unknown."}),
    tool("agent_workflow_start",
         "Start feature, bugfix, local discussion draft or one-shot read-only research. simulate=true pins stages to mock.",
         ["request"], request=TEXT, kind={"type": "string", "enum": ["feature", "bugfix", "discuss", "research"]},
         compact={"type":"boolean"}, background={"type":"boolean"}, simulate={"type": "boolean"}, context={"type": "object", "properties": {
             "source_agent": TEXT, "source_session_id": TEXT, "conversation_summary": TEXT, "confirmed_requirements": STRINGS,
             "decisions": STRINGS, "relevant_files": STRINGS, "acceptance_criteria": STRINGS,
             "review_focus": STRINGS,
             "research_evidence": {"type":"object","maxProperties":32,
                 "additionalProperties":{"type":"string","minLength":1,"maxLength":800},
                 "description":"For research with an API plan model, map each relevant path to observed sanitized facts with locations or an explicit reason unavailable. Never send whole files or secrets."},
         }}),
    tool("agent_workflow_status", "Read stage results and the next executor.",
         ["workflow_id"], workflow_id=TEXT, compact={"type":"boolean"}),
    tool("agent_workflow_advance",
         "In discussion, plan with confirmed=true may include note for final user decisions. At waiting_approval use note to save decisions without executing. Only approve with explicit confirmation. Include user answers in note and paths to compare in changed_files.",
         ["workflow_id", "action", "revision"], workflow_id=TEXT, revision={"type": "integer"},
         action={"type": "string", "enum": ["approve", "report", "retry", "cancel", "pause", "resume", "note", "plan", "fix", "accept", "recover", "rereview"]},
         review_files={"type":"array","items":TEXT,"maxItems":32,"description":"Only source paths explicitly approved for transmission to review_provider. Requires confirmed=true."},
         review_provider=TEXT,
         review_diff_files={**STRINGS, "minItems":1, "maxItems":32,
             "description":"Only on CLI approve. Separately authorize sending before/after diffs including deleted lines to the API reviewer. Must be a subset of review_files. Omit unless explicitly approved."},
         review_confirmation_id={"type":"string","description":"When review_change contains confirmation_id, echo it only after user confirms the changed API profile for retry or rereview."},
         verify_unittest={"type":"string","description":"Only on approve with explicit user consent to run this Python unittest module locally after CLI development. Dotted module name, never a shell command."},
         verify_maven={"type":"string","description":"Only on approve with explicit consent to run Maven test offline in the project root after CLI development, 120s. One fully qualified Java test class. Mutually exclusive with verify_unittest."},
         note=TEXT, background={"type":"boolean"}, compact={"type":"boolean"},
         confirmed={"type": "boolean"}, implementation_notes=TEXT, changed_files=STRINGS, test_results=STRINGS),
]


def _background(engine: WorkflowEngine, name: str, arguments: dict, compact: bool):
    # Pin the adapter mapping and role selections through the automatic review.
    worker = WorkflowEngine(Router(dict(engine.router.providers), engine.store),
                            engine.config, dict(engine.selections))
    ready = Future()
    worker.on_started = lambda wid: ready.set_result(wid) if not ready.done() else None

    def run():
        try:
            result = call_workflow(worker, name, dict(arguments, compact=True))
            if not ready.done():
                ready.set_result(result["workflow_id"])
        except Exception as exc:
            if not ready.done():
                ready.set_exception(exc)
            else:
                import sys
                print(f"Workflow worker ended with {type(exc).__name__}. Check workflow status.", file=sys.stderr)

    Thread(target=run, daemon=True).start()
    wid = ready.result()
    return engine.view(engine.load(wid), compact=compact)


def call_workflow(engine: WorkflowEngine, name: str, arguments: dict):
    arguments = dict(arguments)
    compact = arguments.pop("compact", False)
    if type(compact) is not bool:
        raise ValueError("compact must be boolean")
    if name == "agent_workflow_progress":
        return engine.progress(engine.load(arguments["workflow_id"]))
    if name in ("agent_workflow_start", "agent_workflow_advance"):
        background = arguments.pop("background", False)
        if type(background) is not bool:
            raise ValueError("background must be boolean")
        if background:
            return _background(engine, name, arguments, compact)
    if name == "agent_workflow_history":
        return engine.history(**arguments)
    if name == "agent_workflow_followup":
        flow = engine.followup(**arguments)
    elif name == "agent_workflow_change":
        flow = engine.change(**arguments)
    elif name == "agent_workflow_start":
        flow = engine.start(**arguments)
    elif name == "agent_workflow_status":
        flow = engine.load(arguments["workflow_id"])
    elif name == "agent_workflow_advance":
        if type(arguments.get("revision")) is not int:
            raise ValueError("read current revision with agent_workflow_status first")
        flow = engine.advance(**arguments)
    else:
        raise ValueError("unknown workflow tool")
    return engine.view(flow, compact=compact)
