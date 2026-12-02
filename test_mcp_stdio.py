import asyncio
import json
import sys
from pathlib import Path


def test_stdio_discovers_tools_and_keeps_stdout_clean(monkeypatch):
    monkeypatch.setenv("EAM_ADAPTER", "sqlite")

    async def check():
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "assistant.mcp_stdio",
            cwd=Path(__file__).resolve().parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        async def send(method, *, request_id=None, params=None):
            message = {"jsonrpc": "2.0", "method": method}
            if request_id is not None:
                message["id"] = request_id
            if params is not None:
                message["params"] = params
            process.stdin.write(json.dumps(message).encode() + b"\n")
            await process.stdin.drain()

        async def receive(request_id):
            response = json.loads(await process.stdout.readline())
            assert response["jsonrpc"] == "2.0"
            assert response["id"] == request_id
            return response["result"]

        try:
            async with asyncio.timeout(10):
                await send(
                    "initialize",
                    request_id=1,
                    params={
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "smoke-test", "version": "1"},
                    },
                )
                assert (await receive(1))["serverInfo"]["name"] == "machine-monitor"
                await send("notifications/initialized")
                await send("tools/list", request_id=2)
                result = await receive(2)
                assert {tool["name"] for tool in result["tools"]} == {
                    "fleet_status",
                    "engine_detail",
                    "work_orders",
                    "parts_for",
                }

                process.stdin.close()
                stdout, stderr = await process.communicate()
                assert process.returncode == 0
                assert stdout == b""
                assert b"Starting Machine Monitor MCP over stdio" in stderr
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    asyncio.run(check())
