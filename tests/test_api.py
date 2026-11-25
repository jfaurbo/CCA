"""API contract tests for Stage 1a FastAPI server (zero extra test dependencies)."""

from __future__ import annotations

import asyncio
import json
import unittest
from typing import Any

from backend.api import app


def _asgi_request(method: str, path: str, json_body: dict[str, Any] | None = None) -> tuple[int, bytes]:
    """Execute a lightweight in-process ASGI request against the FastAPI app."""
    body_bytes = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    headers = [(b"host", b"testserver")]
    if json_body is not None:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent = False
    status_code = 500
    chunks: list[bytes] = []
    done_event = asyncio.Event()

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                done_event.set()

    asyncio.run(app(scope, receive, send))
    return status_code, b"".join(chunks)


class TestBarrierAPI(unittest.TestCase):
    """Verify thin HTTP transport layer delegates accurately to backend engine."""

    def test_health_endpoint(self) -> None:
        status, body = _asgi_request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok", "stage": "1b"})

    def test_config_endpoint_returns_schema_and_initial_result(self) -> None:
        status, body = _asgi_request("GET", "/api/config")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("schema", data)
        self.assertIn("initial_result", data)
        self.assertIn("archetypes", data["schema"])
        self.assertEqual(len(data["schema"]["archetypes"]), 6)
        self.assertEqual(data["schema"]["threat"]["assumption_id"], "ASM-002")
        self.assertAlmostEqual(data["initial_result"]["r_eff_km"], 13.5, places=5)
        self.assertIn("tracking", data["initial_result"])
        self.assertIn("archetype_feasibility", data["initial_result"]["tracking"])

    def test_evaluate_endpoint_spacing_clamping_and_gap(self) -> None:
        # Coverage gap case
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={
                "corridor_width_km": 240.0,
                "transit_depth_km": 80.0,
                "array_length_m": 200.0,
                "node_count": 4,
                "eta": 0.75,
                "v_quiet_knots": 9.0,
                "c_fixed_usd": 1500000.0,
                "c_per_meter_usd": 3000.0,
            },
        )
        self.assertEqual(status, 200)
        gap_data = json.loads(body)
        self.assertTrue(gap_data["has_coverage_gap"])
        self.assertEqual(gap_data["delta_x_min_km"], 0.0)
        self.assertEqual(gap_data["timeline"]["t_exp_s"], 0.0)
        self.assertFalse(gap_data["tracking"]["handoff_pass"])

        # Clamping case (d < 0.5 * R_eff)
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={
                "corridor_width_km": 60.0,
                "transit_depth_km": 80.0,
                "array_length_m": 300.0,
                "node_count": 20,
                "eta": 0.85,
                "v_quiet_knots": 8.0,
                "c_fixed_usd": 1500000.0,
                "c_per_meter_usd": 3000.0,
            },
        )
        self.assertEqual(status, 200)
        clamp_data = json.loads(body)
        self.assertTrue(clamp_data["min_spacing_clamped"])
        self.assertLess(clamp_data["effective_n"], 20)

        # Stage 1b Sprint mode + UUV relay field
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={
                "sub_speed_mode": "sprint",
                "v_sprint_sub_knots": 25.0,
                "tracker_archetype": "uuv_relay_field",
                "d_prosecute_km": 40.0,
            },
        )
        self.assertEqual(status, 200)
        sprint_data = json.loads(body)
        self.assertEqual(sprint_data["sub_speed_mode"], "sprint")
        self.assertTrue(sprint_data["tracking"]["feasible"])
        self.assertFalse(sprint_data["tracking"]["archetype_feasibility"]["usv"]["feasible"])

    def test_root_serves_html(self) -> None:
        status, body = _asgi_request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Hybrid Fleet Costing Model", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
