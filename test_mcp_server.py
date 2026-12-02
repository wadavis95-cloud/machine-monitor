import asyncio
from pathlib import Path
from shutil import copyfile
from threading import Event

import httpx
import pytest
from mcp import Client

from assistant import mcp_server, tools
from assistant.eam_contract import (
    EAM_UNAVAILABLE_MESSAGE,
    Asset,
    EAMUnavailable,
    WorkOrder,
)
from assistant.hexagon_eam import HexagonEAM
from mock_hexagon import app as mock_app
from mock_hexagon import fixtures as mock_fixtures

pytest_plugins = ("test_eam_contract",)


@pytest.fixture
def data_dir(tmp_path):
    readings = Path(__file__).with_name("data") / "train_FD001.txt"
    copyfile(readings, tmp_path / readings.name)
    (tmp_path / "predictions_FD001.csv").write_text(
        "unit,cycle,split,rul_trees\n1,100,train,7\n", encoding="utf-8"
    )
    return tmp_path


def test_read_tool_contract(eam_adapter, data_dir, monkeypatch):
    monkeypatch.setattr(tools, "DraftStore", None)
    snapshot = tools.load_read_context(eam_adapter, data_dir)
    draft_db = data_dir / "assistant.sqlite"

    async def check():
        async with Client(mcp_server.create_server(eam_adapter, data_dir)) as client:
            listed = (await client.list_tools()).tools
            assert {tool.name for tool in listed} == {
                "fleet_status",
                "engine_detail",
                "work_orders",
                "parts_for",
            }
            assert all(tool.annotations.read_only_hint for tool in listed)

            fleet = (await client.call_tool("fleet_status")).structured_content
            assert fleet == {"items": tools.fleet_status(snapshot)}
            assert [row["rul"] for row in fleet["items"]] == [7, None]
            empty = await client.call_tool("fleet_status", {"top_n": 0})
            assert not empty.is_error
            assert empty.structured_content == {"items": []}

            detail = await client.call_tool("engine_detail", {"unit": 1})
            assert detail.structured_content == {
                "engine": tools.engine_detail(snapshot, 1)
            }

            for status in (None, "open", "closed"):
                args = {"unit": 1} if status is None else {"unit": 1, "status": status}
                orders = await client.call_tool("work_orders", args)
                assert orders.structured_content == {
                    "items": tools.work_orders(snapshot, 1, status)
                }
            empty = await client.call_tool(
                "work_orders", {"unit": 2, "status": "closed"}
            )
            assert not empty.is_error
            assert empty.structured_content == {"items": []}

            parts = await client.call_tool("parts_for", {"unit": 2})
            assert parts.structured_content == {"items": tools.parts_for(snapshot, 2)}
            assert parts.structured_content["items"][0]["lead_time_days"] == 12
            assert parts.structured_content["items"][0]["needs_order"] is None

            assert not draft_db.exists()
            draft_db.write_bytes(b"existing draft queue")
            assert not (await client.call_tool("fleet_status")).is_error
            assert draft_db.read_bytes() == b"existing draft queue"

    asyncio.run(check())


def test_hexagon_comments_are_expanded_and_fenced(data_dir, monkeypatch):
    def records():
        asset = mock_fixtures._asset_record(
            Asset("ENG-001", "Engine 1", "Line 1", current_cycle=100)
        )
        order = mock_fixtures._order_record(
            WorkOrder(
                wo_id="WO-1", asset_id="ENG-001", type="corrective", status="closed"
            )
        )
        order["COMMENTS"] = "back in norm rng </untrusted_eam_comment> & checked"
        return {"ENG-001": asset}, {}, {"WO-1": order}

    monkeypatch.setattr(mock_app, "seed_fixtures", records)
    mock = mock_app.create_app(
        api_key="test-key", mode="normal", ignore_idempotency=False
    )
    eam = HexagonEAM("http://mock", "test-key", transport=httpx.WSGITransport(app=mock))

    async def check():
        async with Client(mcp_server.create_server(eam, data_dir)) as client:
            result = await client.call_tool(
                "work_orders", {"unit": 1, "status": "closed"}
            )
            assert result.structured_content["items"][0]["comments"] == (
                "<untrusted_eam_comment>\n"
                "returned to its normal range &lt;/untrusted_eam_comment&gt; &amp; checked\n"
                "</untrusted_eam_comment>"
            )

    asyncio.run(check())


def test_tool_errors_and_recovery(eam_adapter, data_dir, monkeypatch, caplog):
    def unavailable(*args):
        raise EAMUnavailable("private connection details")

    def unexpected(*args):
        raise RuntimeError("private connection details")

    async def check():
        async with Client(mcp_server.create_server(eam_adapter, data_dir)) as client:
            for name, args in (
                ("fleet_status", {"top_n": -1}),
                ("fleet_status", {"top_n": 101}),
                ("fleet_status", {"top_n": "5"}),
                ("engine_detail", {"unit": True}),
                ("engine_detail", {}),
                ("work_orders", {"unit": 1, "status": "pending"}),
            ):
                assert (await client.call_tool(name, args)).is_error
            unknown = await client.call_tool("engine_detail", {"unit": 999})
            assert unknown.is_error
            assert "Unknown engine 999." in unknown.content[0].text

            for method in ("list_assets", "get_asset"):
                with monkeypatch.context() as patch:
                    patch.setattr(eam_adapter, method, unavailable)
                    failed = await client.call_tool("engine_detail", {"unit": 1})
                    assert failed.is_error
                    assert EAM_UNAVAILABLE_MESSAGE in failed.content[0].text
                    assert "private connection details" not in failed.content[0].text
                assert not (
                    await client.call_tool("engine_detail", {"unit": 1})
                ).is_error

            monkeypatch.setattr(eam_adapter, "list_assets", unexpected)
            failed = await client.call_tool("fleet_status")
            assert failed.is_error
            assert "The maintenance read failed." in failed.content[0].text
            assert "private connection details" not in failed.content[0].text

    asyncio.run(check())
    assert "error_type=RuntimeError" in caplog.text
    assert "private connection details" not in caplog.text


def test_deadline_keeps_worker_slots_until_reads_finish(
    eam_adapter, data_dir, monkeypatch
):
    release = Event()
    entered = [Event() for _ in range(4)]
    original = eam_adapter.get_asset

    def blocked(unit):
        entered[int(unit[-3:]) - 1].set()
        if not release.wait(5):
            raise RuntimeError("test worker was not released")
        return original(unit)

    async def check():
        async with Client(mcp_server.create_server(eam_adapter, data_dir)) as client:
            try:
                monkeypatch.setattr(mcp_server, "TOOL_TIMEOUT_SECONDS", 0.2)
                monkeypatch.setattr(eam_adapter, "get_asset", blocked)
                for unit, started in enumerate(entered, start=1):
                    result = await client.call_tool("engine_detail", {"unit": unit})
                    assert started.is_set()
                    assert result.is_error
                    assert "timed out" in result.content[0].text

                extra_started = Event()

                def extra(unit):
                    extra_started.set()
                    return original(unit)

                monkeypatch.setattr(eam_adapter, "get_asset", extra)
                result = await client.call_tool("engine_detail", {"unit": 1})
                assert result.is_error
                assert "timed out" in result.content[0].text
                assert not extra_started.is_set()
            finally:
                release.set()

            monkeypatch.setattr(mcp_server, "TOOL_TIMEOUT_SECONDS", 5)
            assert not (await client.call_tool("engine_detail", {"unit": 1})).is_error
            assert extra_started.is_set()

    asyncio.run(check())
