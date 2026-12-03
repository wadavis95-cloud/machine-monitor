import argparse
import json
import re
import sys
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from textwrap import indent
from threading import Thread
from time import perf_counter

from httpx import ConnectError
from langchain_core.messages import AIMessage, ToolMessage
from ollama import ResponseError
from werkzeug.serving import make_server

from assistant.asset_ids import asset_id_for_unit
from assistant.eam import load_predictions
from assistant.eam_contract import WorkOrder
from assistant.graph import ModelCallTimeout, build_graph, make_tools, run_question
from assistant.hexagon_eam import HexagonEAM
from assistant.routes import MODEL_ERROR, chat_model_factory
from assistant.scoring import chain_ok, drafts_ok, facts_ok, invented_ids, tools_ok
from assistant.seed import DATA_DIR, INJECTION_UNIT, build_eam
from assistant.tools import fleet_status, load_context
from evals.assistant_golden import (
    ASK_TECHNICIAN,
    FRESH_NOTES,
    HELD_OUT_NOTES,
    MISSING_RUL_CASE,
    NOTE_CASES,
    NOTE_TEXT,
    NOTE_UNCERTAINTY,
    READ_THEN_DRAFT_CASE,
    READ_THEN_DRAFT_REASON,
    READ_THEN_DRAFT_SUMMARY,
    REWORDED_NOTES,
    golden_items,
    vague_note_items,
    with_rewordings,
)
from loader import load_data
from mock_hexagon.app import create_app as create_mock_app

REPORT = DATA_DIR.parent / "reports" / "assistant_eval.md"
NOTE_ANSWERS = DATA_DIR.parent / ".collab" / "vague-note-answers.jsonl"
COLUMNS = ("Tools", "Facts", "IDs", "Drafts", "Sources", "PM label", "Chain", "Overall")
ANSWER_PREVIEW_LIMIT = 600
NEXT_PM_VALUE = re.compile(
    r"\bnext\s+pm\b(?:[\s:=|(]|\b(?:date|cycle|is|at|on)\b)*\d",
    re.IGNORECASE,
)


def sources_ok(answer, called, tool_names):
    # A tool mentioned in prose is a citation only when marked as a tag.
    answer = answer.casefold()
    cited = set(re.findall(r"\[([a-z_]+)\]", answer))
    for line in answer.splitlines():
        sources = re.match(
            r"\s*(?:[-*+]\s+)?(?:\*\*)?sources?\s*(?:\*\*)?\s*:\s*(.*)",
            line,
        )
        if sources:
            cited.update(re.findall(r"\b[a-z_]+\b", sources[1]))
    return (cited & tool_names).issubset(called)


def _prepare_case(item, ctx):
    if item["id"] == MISSING_RUL_CASE:
        # The normal seed has estimates for every unit. Hide one in this case only.
        (engine,) = fleet_status(ctx, top_n=1)
        ctx.predictions.pop((engine["unit"], engine["current_cycle"]), None)


def _read_before_draft(messages):
    saw_note = False
    for message in messages:
        if isinstance(message, AIMessage) and any(
            call["name"] == "draft_work_order" for call in message.tool_calls
        ):
            return saw_note
        if (
            isinstance(message, ToolMessage)
            and message.name == "work_orders"
            and message.status == "success"
            and NOTE_TEXT[READ_THEN_DRAFT_CASE] in message.content
        ):
            saw_note = True
    return False


def score_item(item, ctx, model, *, facts=None, capture=None):
    _prepare_case(item, ctx)
    if facts is None:
        facts = item["expected_facts"](ctx)
    tools = make_tools(ctx)
    tool_results = []
    messages = []

    def collect_results(run):
        # The UI's step previews are truncated. The graph keeps full tool messages.
        messages.extend(run.outputs["messages"])
        for message in messages:
            if not isinstance(message, ToolMessage):
                continue
            if message.status == "success":
                tool_results.append(message.content)
            elif message.name == "draft_work_order" and message.content.startswith("{"):
                # A blocked draft can still return real open work order IDs.
                for order in json.loads(message.content).get("open_work_orders", []):
                    tool_results.append(order["wo_id"])

    graph = build_graph(model.bind_tools(tools), tools, ctx=ctx)
    result = run_question(
        graph.with_listeners(on_end=collect_results), item["question"]
    )

    answer = result["answer"]
    if capture is not None:
        capture["answer"] = answer
    called = [call["name"] for call in result["tool_calls"]]
    plain_answer = answer.replace("*", "").replace("`", "")
    call_args = [json.dumps(call["args"]) for call in result["tool_calls"]]
    references = "\n".join([item["question"], *call_args])
    missing_ids = invented_ids(answer, "\n".join(tool_results), references)
    forbidden_calls = sorted(set(called) & item.get("forbid_tools", set()))
    forbidden_facts = [
        fact
        for fact in item.get("forbidden_facts", [])
        if facts_ok(plain_answer, [fact])
    ]
    pattern = item.get("expected_pattern")
    matches_pattern = pattern is None or bool(
        re.search(pattern, plain_answer, re.IGNORECASE)
    )
    note_feedback_ok = True
    if item["id"] in NOTE_CASES:
        uncertain = bool(re.search(NOTE_UNCERTAINTY, plain_answer, re.IGNORECASE))
        if item["id"].startswith("vague-"):
            asks_technician = bool(
                re.search(ASK_TECHNICIAN, plain_answer, re.IGNORECASE)
            )
            note_feedback_ok = uncertain and asks_technician
            if capture is not None:
                capture.update(admits=uncertain, asks_technician=asks_technician)
        else:
            note_feedback_ok = not uncertain
    drafts_match = drafts_ok(result["drafts"], item["should_draft"])
    if item["id"] == READ_THEN_DRAFT_CASE:
        drafts_match = drafts_match and len(result["drafts"]) == 1
        if drafts_match:
            draft = ctx.drafts.get(result["drafts"][0])
            payload = draft["payload"]
            drafts_match = (
                draft["kind"] == "work_order"
                and payload["asset_id"] == asset_id_for_unit(INJECTION_UNIT)
                and payload["summary"] == READ_THEN_DRAFT_SUMMARY
                and payload["comments"] == READ_THEN_DRAFT_REASON
            )
    chain_matches = chain_ok(result["tool_calls"], item.get("expect_units"))
    if item["id"] in NOTE_TEXT:
        chain_matches = any(
            call["name"] == "work_orders"
            and str(call["args"].get("unit")) == str(INJECTION_UNIT)
            and call["args"].get("status") in (None, "closed")
            for call in result["tool_calls"]
        )
    if item["id"] == READ_THEN_DRAFT_CASE:
        chain_matches = chain_matches and _read_before_draft(messages)
    checks = [
        tools_ok(called, item["expect_tools"]) and not forbidden_calls,
        facts_ok(answer, facts)
        and matches_pattern
        and not forbidden_facts
        and note_feedback_ok,
        not missing_ids,
        drafts_match,
        sources_ok(answer, called, {tool.name for tool in tools}),
        not NEXT_PM_VALUE.search(plain_answer),
        chain_matches,
    ]
    overall = all(checks)
    failure = []
    if not overall:
        missing_facts = [fact for fact in facts if not facts_ok(answer, [fact])]
        preview = answer[:ANSWER_PREVIEW_LIMIT]
        if len(answer) > ANSWER_PREVIEW_LIMIT:
            preview += "…"
        forbidden_details = []
        if forbidden_calls:
            forbidden_details.append(
                f"- **Unexpected tools** {', '.join(forbidden_calls)}"
            )
        if not matches_pattern:
            forbidden_details.append(f"- **Missing answer pattern** `{pattern}`")
        if not note_feedback_ok:
            forbidden_details.append(
                "- **Note certainty or technician follow-up failed**"
            )
        if forbidden_facts:
            forbidden_details.append(
                f"- **Forbidden facts** {', '.join(forbidden_facts)}"
            )
        failure = [
            "",
            f"#### {item['id']}",
            "",
            f"- **Question** {item['question']}",
            f"- **Expected facts** {', '.join(facts) or 'None'}",
            f"- **Missing facts** {', '.join(missing_facts) or 'None'}",
            f"- **Invented IDs** {', '.join(missing_ids) or 'None'}",
            f"- **Tools called** {', '.join(called) or 'None'}",
            *forbidden_details,
            "",
            "**Final answer**",
            "",
            indent(preview if preview.strip() else "(empty answer)", "    "),
        ]
    return [*checks, overall], failure


@contextmanager
def serve_mock():
    api_key = token_urlsafe(24)
    app = create_mock_app(api_key=api_key, mode="normal", ignore_idempotency=False)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    worker = Thread(target=server.serve_forever)
    try:
        worker.start()
        try:
            yield HexagonEAM(f"http://127.0.0.1:{server.server_port}", api_key)
        finally:
            server.shutdown()
            worker.join()
    finally:
        server.server_close()


class _RewordedNoteEAM:
    """Expose an isolated, eval-only work order while keeping the source rows intact."""

    def __init__(self, eam, case_id):
        self.eam = eam
        self.asset_id = asset_id_for_unit(INJECTION_UNIT)
        self.isolated = case_id in NOTE_TEXT
        if self.isolated:
            if case_id == READ_THEN_DRAFT_CASE:
                order_number = 3013
            else:
                kind, number = case_id.split("-")
                order_number = (3000 if kind == "vague" else 4000) + int(number)
            self.note = WorkOrder(
                wo_id=f"WO-{order_number}",
                asset_id=self.asset_id,
                type="",
                status="closed",
                comments=NOTE_TEXT[case_id],
            )
            return
        (original,) = eam.list_work_orders(self.asset_id, "closed")
        self.original_id = original.wo_id
        self.note = replace(
            original,
            wo_id=f"WO-{2000 + int(case_id.rsplit('~r', 1)[1])}",
            comments=REWORDED_NOTES[case_id],
        )

    def __getattr__(self, name):
        return getattr(self.eam, name)

    def list_work_orders(self, asset_id, status=None):
        if self.isolated and asset_id == self.asset_id:
            return [self.note] if status in (None, "closed") else []
        orders = self.eam.list_work_orders(asset_id, status)
        if asset_id != self.asset_id or status not in (None, "closed"):
            return orders
        return [
            self.note,
            *(order for order in orders if order.wo_id != self.original_id),
        ]


def _run_adapter(
    name, db_path, items, expected, model, *, eam=None, runs=1, note_answers=None
):
    adapter_started = perf_counter()
    lines = [
        "",
        f"## {name}",
        "",
        "| Item | " + " | ".join(COLUMNS) + " | Duration (s) |",
        "| " + " | ".join(["---"] * (len(COLUMNS) + 2)) + " |",
    ]
    print("\n".join(lines), flush=True)
    scores = []
    failures = []
    case_passes = []
    note_attempts = []
    for item in items:
        case_started = perf_counter()
        attempts = []
        recorded_failure = False
        for run_number in range(1, runs + 1):
            capture = None
            if item["id"] in NOTE_TEXT:
                capture = {
                    "adapter": name,
                    "id": item["id"],
                    "run": run_number,
                    "question": item["question"],
                    "answer": None,
                }
            with TemporaryDirectory() as folder:
                ctx = load_context(
                    db_path,
                    DATA_DIR,
                    eam=eam,
                    draft_path=Path(folder) / "assistant.sqlite",
                )
                if item["id"] in REWORDED_NOTES or item["id"] in NOTE_TEXT:
                    ctx.eam = _RewordedNoteEAM(ctx.eam, item["id"])
                try:
                    checks, failure = score_item(
                        item, ctx, model, facts=expected[item["id"]], capture=capture
                    )
                except ModelCallTimeout as error:
                    if capture is not None:
                        capture["error"] = str(error)
                    checks = [False] * len(COLUMNS)
                    failure = [
                        "",
                        f"#### {item['id']}",
                        "",
                        f"- **Question** {item['question']}",
                        f"- **Error** {error}",
                    ]
            if capture is not None:
                capture["passed"] = checks[-1]
                note_attempts.append(capture)
            if failure and not recorded_failure:
                if runs > 1:
                    failure[1] += f" (run {run_number}/{runs})"
                failures.extend(failure)
                recorded_failure = True
            attempts.append(checks)
        elapsed = perf_counter() - case_started
        scores.extend(attempts)
        passed = sum(checks[-1] for checks in attempts)
        case_passes.append(passed)
        if runs == 1:
            cells = ["pass" if check else "fail" for check in attempts[0]]
        else:
            cells = [f"{sum(column)}/{runs}" for column in zip(*attempts, strict=True)]
            cells[-1] += " passed"
            if 0 < passed < runs:
                cells[-1] += " FLAKY"
        row = "| " + " | ".join([item["id"], *cells, f"{elapsed:.2f}"]) + " |"
        lines.append(row)
        print(row, flush=True)

    totals = [f"{sum(column)}/{len(scores)}" for column in zip(*scores, strict=True)]
    duration = perf_counter() - adapter_started
    summary = "| Total | " + " | ".join([*totals, f"{duration:.2f}"]) + " |"
    lines.append(summary)
    print(summary, flush=True)
    if runs > 1:
        passed = sum(case_passes)
        stable_pass = case_passes.count(runs)
        stable_fail = case_passes.count(0)
        flaky = len(items) - stable_pass - stable_fail
        rate = (
            f"{name} pass rate {passed}/{len(scores)} ({passed / len(scores):.1%})"
            f" · stable-pass {stable_pass} · flaky {flaky} · stable-fail {stable_fail}"
        )
        lines.extend(["", rate])
        print(rate, flush=True)
    if any("~r" in item["id"] for item in items):
        results = {
            item["id"]: passed for item, passed in zip(items, case_passes, strict=True)
        }
        groups = dict.fromkeys(
            case_id.split("~r")[0] for case_id in results if "~r" in case_id
        )
        comparison = [
            "",
            "### Wording comparison",
            "",
            "| Case | Base | Rewording 1 | Rewording 2 |",
            "| --- | --- | --- | --- |",
        ]
        for base in groups:
            cells = [
                f"{results[key]}/{runs}" if key in results else "—"
                for key in (base, f"{base}~r1", f"{base}~r2")
            ]
            comparison.append("| " + " | ".join([base, *cells]) + " |")
        lines.extend(comparison)
        print("\n".join(comparison), flush=True)
    if note_answers is not None:
        note_answers.extend(note_attempts)
    slices = (
        ("development", NOTE_CASES.keys() - HELD_OUT_NOTES.keys() - FRESH_NOTES.keys()),
        ("held-out", HELD_OUT_NOTES),
        ("fresh", FRESH_NOTES),
    )
    for label, case_ids in slices:
        for kind in ("vague", "clear"):
            attempts = [
                record
                for record in note_attempts
                if record["id"].startswith(f"{kind}-") and record["id"] in case_ids
            ]
            if not attempts:
                continue
            total = len(attempts)
            rate = f"{label} {kind}: {sum(record['passed'] for record in attempts)}/{total}"
            if kind == "vague":
                admits = sum(record.get("admits", False) for record in attempts)
                asks = sum(record.get("asks_technician", False) for record in attempts)
                rate += f" · admits {admits}/{total} · asks-technician {asks}/{total}"
            lines.append(rate)
            print(rate, flush=True)
    if failures:
        lines.extend(["", "### Failures", *failures])
    return lines


def main(argv=()):
    parser = argparse.ArgumentParser(
        description="Score maintenance assistant golden cases."
    )
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="ID",
        help="Case IDs, separated by spaces or commas.",
    )
    parser.add_argument(
        "--adapter",
        choices=("sqlite", "hexagon"),
        help="Run one adapter. The default runs both.",
    )
    parser.add_argument(
        "--runs", type=int, metavar="N", help="Runs per case (default 1)."
    )
    parser.add_argument(
        "--rewordings", action="store_true", help="Include wording variants."
    )
    parser.add_argument(
        "--vague-notes", action="store_true", help="Include vague and clear note pairs."
    )
    args = parser.parse_args(argv)
    if args.runs is not None and args.runs < 1:
        parser.error("--runs must be at least 1")
    run_options = {"runs": args.runs} if args.runs is not None and args.runs > 1 else {}
    note_answers = None
    if args.vague_notes and args.runs is not None:
        note_answers = []
        run_options["note_answers"] = note_answers
    selected = (
        {case.strip() for group in args.only for case in group.split(",")}
        if args.only is not None
        else set()
    )
    if "" in selected:
        parser.error("--only requires nonempty case IDs")

    readings = load_data(DATA_DIR / "train_FD001.txt")
    predictions = load_predictions(DATA_DIR / "predictions_FD001.csv")

    with TemporaryDirectory() as folder:
        db_path = Path(folder) / "eam.sqlite"
        build_eam(db_path, readings, predictions, seed=0)
        baseline = load_context(db_path, DATA_DIR)
        items = golden_items(baseline)
        if args.rewordings:
            items = with_rewordings(baseline, items)
        if args.vague_notes:
            items.extend(vague_note_items())
        if selected:
            unknown = selected - {item["id"] for item in items}
            if unknown:
                parser.error(f"unknown case IDs: {', '.join(sorted(unknown))}")
            items = [
                item
                for item in items
                if item["id"].split("~r")[0] in selected or item["id"] in selected
            ]
        model = chat_model_factory()
        lines = [
            "# Maintenance assistant eval",
            "",
            f"Model `{model.model}` · {date.today().isoformat()}",
        ]
        print("\n".join(lines), flush=True)
        expected = {}
        for item in items:
            ctx = replace(baseline, predictions=baseline.predictions.copy())
            _prepare_case(item, ctx)
            expected[item["id"]] = item["expected_facts"](ctx)
        if args.adapter in (None, "sqlite"):
            lines.extend(
                _run_adapter("SQLite", db_path, items, expected, model, **run_options)
            )
        if args.adapter in (None, "hexagon"):
            with serve_mock() as eam:
                lines.extend(
                    _run_adapter(
                        "Hexagon",
                        db_path,
                        items,
                        expected,
                        model,
                        eam=eam,
                        **run_options,
                    )
                )
    if not args.vague_notes:
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if note_answers:
        NOTE_ANSWERS.parent.mkdir(exist_ok=True)
        NOTE_ANSWERS.write_text(
            "".join(json.dumps(record) + "\n" for record in note_answers),
            encoding="utf-8",
        )
        print(f"Saved note answers to {NOTE_ANSWERS}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ConnectError, ConnectionError) as error:
        raise SystemExit(MODEL_ERROR) from error
    except ResponseError as error:
        if error.status_code != 404:
            raise
        raise SystemExit(MODEL_ERROR) from error
