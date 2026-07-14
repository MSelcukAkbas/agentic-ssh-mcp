"""
Smoke tests — no real SSH server needed.

Run with:  python -m pytest tests/smoke_test.py -v
or:        python tests/smoke_test.py
"""

import asyncio
import json
import sys
import os

# Make sure we can import the app package
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastmcp import Client
from app.main import mcp, _db, _repo
from app.summarizer.model_manager import OllamaModelManager

# Mock Ollama startup connection check for tests
OllamaModelManager.test_connection = lambda self: None


async def _check_password_masked(job_id: str) -> bool:
    """Verify that the request_log row for this job never stored the password."""
    async with _db.conn.execute(
        "SELECT input_json FROM request_log WHERE tool_name = 'ssh_execute' ORDER BY id DESC LIMIT 5"
    ) as cur:
        rows = await cur.fetchall()
    for row in rows:
        data = json.loads(row["input_json"])
        if data.get("password") not in (None, "***"):
            return False
    return True


async def main() -> None:
    print("=== SSH MCP Smoke Tests ===\n")
    passed = 0
    failed = 0

    async with Client(mcp) as client:

        # ------------------------------------------------------ Test 1: ssh_execute
        print("[1] ssh_execute to unreachable host (sync) ...")
        result = await client.call_tool(
            "ssh_execute",
            {
                "host": "198.51.100.1",   # TEST-NET — guaranteed unreachable
                "username": "test",
                "password": "s3cr3t",
                "command": "echo hello",
                "timeout": 5,
            },
        )
        data = result.data
        assert data.get("job_id"), f"Expected job_id, got: {data}"
        assert data.get("status") in ("failed", "timeout"), f"Expected failed/timeout, got: {data}"
        assert data.get("source") == "execution", f"Expected source 'execution', got: {data.get('source')}"
        assert data.get("authority") == "primary", f"Expected authority 'primary', got: {data.get('authority')}"
        assert data.get("details_available") is True, f"details_available should be True: {data}"
        assert "stdout" not in data, f"Stdout should NOT be present: {data}"
        assert "stderr" not in data, f"Stderr should NOT be present: {data}"
        # Hata durumu olduğu için tail otomatik eklenmiş olmalı!
        assert "tail" in data, f"Tail should be automatically present on error/failure: {data}"
        job_id = data["job_id"]
        print(f"   [OK] job_id={job_id}  status={data['status']}  source={data['source']}  tail={repr(data['tail'][:40])}")
        passed += 1

        # ------------------------------------------------------ Test 2: password masked
        print("[2] Password masking in request_log ...")
        masked = await _check_password_masked(job_id)
        assert masked, "Password was NOT masked in request_log!"
        print("   [OK] Password is '***' in request_log")
        passed += 1

        # ------------------------------------------------------ Test 3: check_job_status
        print("[3] check_job_status ...")
        result2 = await client.call_tool("check_job_status", {"job_id": job_id})
        data2 = result2.data
        assert data2.get("status") in ("failed", "timeout"), f"Unexpected status: {data2}"
        assert data2.get("source") == "status", f"Expected source 'status', got: {data2.get('source')}"
        assert data2.get("authority") == "replica", f"Expected authority 'replica', got: {data2.get('authority')}"
        assert data2.get("details_available") is True, f"details_available should be True: {data2}"
        assert "stdout" not in data2, f"Stdout should NOT be present in check_job_status response: {data2}"
        assert "stderr" not in data2, f"Stderr should NOT be present in check_job_status response: {data2}"
        # Hata durumu olduğu için tail otomatik eklenmiş olmalı!
        assert "tail" in data2, f"Tail should be automatically present in check_job_status on error: {data2}"
        print(f"   [OK] status={data2['status']}  source={data2['source']}")
        passed += 1

        # ------------------------------------------------------ Test 3b: get_job_output
        print("[3b] get_job_output ...")
        result_output = await client.call_tool("get_job_output", {"job_id": job_id})
        data_output = result_output.data
        assert data_output.get("source") == "output", f"Expected source 'output', got: {data_output.get('source')}"
        assert data_output.get("authority") == "snapshot", f"Expected authority 'snapshot', got: {data_output.get('authority')}"
        assert "stdout" in data_output, f"Missing stdout in get_job_output: {data_output}"
        assert "stderr" in data_output, f"Missing stderr in get_job_output: {data_output}"
        print(f"   [OK] get_job_output successfully returns stdout and stderr  source={data_output['source']}")
        passed += 1

        # ------------------------------------------------------ Test 3c: get_job_output unknown job
        print("[3c] get_job_output with unknown job_id ...")
        result_output_nonexistent = await client.call_tool("get_job_output", {"job_id": "nonexistent-id"})
        data_output_nonexistent = result_output_nonexistent.data
        assert data_output_nonexistent.get("error") == "job_not_found", f"Expected job_not_found, got: {data_output_nonexistent}"
        print("   [OK] get_job_output unknown job handled correctly")
        passed += 1

        # ------------------------------------------------------ Test 4: get_ssh_history
        print("[4] get_ssh_history ...")
        result3 = await client.call_tool(
            "get_ssh_history", {"host": "198.51.100.1", "username": "test"}
        )
        data3 = result3.data
        assert data3["count"] >= 1, f"Expected at least 1 job in history, got: {data3}"
        assert any(j["job_id"] == job_id for j in data3["jobs"]), "Job missing from history"
        print(f"   [OK] count={data3['count']}")
        passed += 1

        # ------------------------------------------------------ Test 5: check_job_status unknown job
        print("[5] check_job_status with unknown job_id ...")
        result4 = await client.call_tool("check_job_status", {"job_id": "nonexistent-id"})
        data4 = result4.data
        assert data4.get("error") == "job_not_found", f"Expected job_not_found, got: {data4}"
        print("   [OK] job_not_found returned correctly")
        passed += 1

        # ------------------------------------------------------ Test 6: background job
        print("[6] ssh_execute background mode ...")
        result5 = await client.call_tool(
            "ssh_execute",
            {
                "host": "198.51.100.1",
                "username": "test",
                "password": "s3cr3t",
                "command": "sleep 2",
                "timeout": 3,
                "background": True,
            },
        )
        data5 = result5.data
        assert data5.get("job_id"), f"Expected job_id in background response: {data5}"
        # Status may be 'running' or already 'failed'/'timeout' if it completed instantly
        assert data5.get("status") in ("running", "failed", "timeout"), f"Unexpected status: {data5}"
        print(f"   [OK] background job_id={data5['job_id']}  initial_status={data5['status']}")
        passed += 1

        # ------------------------------------------------------ Test 7: ssh_execute without password
        print("[7] ssh_execute without password (public key / ssh-agent) ...")
        result6 = await client.call_tool(
            "ssh_execute",
            {
                "host": "198.51.100.1",
                "username": "test",
                "command": "echo public_key_test",
                "timeout": 5,
            },
        )
        data6 = result6.data
        assert data6.get("job_id"), f"Expected job_id, got: {data6}"
        assert data6.get("status") in ("failed", "timeout"), f"Expected failed/timeout, got: {data6}"
        assert "tail" in data6, f"Expected tail on failure, got: {data6}"
        print(f"   [OK] job_id={data6['job_id']} status={data6['status']} (successfully tried without password)")
        passed += 1

    print(f"\n=== Results: {passed} passed, {failed} failed ===")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
