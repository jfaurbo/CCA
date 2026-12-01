"""API contract tests for Stage 1b FastAPI server (zero extra test dependencies)."""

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
        self.assertEqual(json.loads(body), {"status": "ok", "stage": "1c.1"})

    def test_config_endpoint_returns_schema_and_initial_result(self) -> None:
        status, body = _asgi_request("GET", "/api/config")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("schema", data)
        self.assertIn("initial_result", data)
        self.assertEqual(len(data["schema"]["archetypes"]), 6)
        self.assertEqual(len(data["schema"]["effectors"]), 4)
        self.assertEqual(data["initial_result"]["simulated_picket_nodes"], 2)
        self.assertIn("sub_trajectory", data["initial_result"])
        self.assertGreaterEqual(len(data["initial_result"]["sub_trajectory"]), 4)
        self.assertIn("effector", data["initial_result"])
        self.assertEqual(data["initial_result"]["effector"]["outcome"]["status"], "NEUTRALIZED")
        self.assertNotIn("total_barrier_cost_usd", data["initial_result"])
        self.assertNotIn("tracking_cost_usd", data["initial_result"]["tracking"])

    def test_evaluate_endpoint_spacing_clamping_gap_heading_and_comms(self) -> None:
        # Coverage gap
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={"picket_spacing_km": 40.0, "array_length_m": 200.0, "eta": 0.75},
        )
        self.assertEqual(status, 200)
        gap_data = json.loads(body)
        self.assertTrue(gap_data["has_coverage_gap"])
        self.assertFalse(gap_data["tracking"]["handoff_pass"])
        self.assertFalse(gap_data["effector"]["outcome"]["engaged"])

        # Spacing floor clamping
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={"picket_spacing_km": 3.0, "array_length_m": 200.0, "eta": 0.75},
        )
        self.assertEqual(status, 200)
        clamp_data = json.loads(body)
        self.assertTrue(clamp_data["min_spacing_clamped"])
        self.assertAlmostEqual(clamp_data["d_km"], 6.75, places=4)

        # Sprint + UUV tapered field (R_comms) + Loitering munition field + Angled post-exit heading ψ=+18°
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={
                "sub_speed_mode": "sprint",
                "v_sprint_sub_knots": 25.0,
                "heading_uncertainty_deg": 20.0,
                "sub_exit_heading_deg": 18.0,
                "tracker_archetype": "uuv_relay_field",
                "tracker_r_comms_km": 18.0,
                "effector_archetype": "loitering_munition",
                "effector_r_comms_km": 18.0,
            },
        )
        self.assertEqual(status, 200)
        sprint_data = json.loads(body)
        self.assertEqual(sprint_data["sub_speed_mode"], "sprint")
        self.assertGreater(sprint_data["acoustic_multiplier"], 1.5)
        self.assertTrue(sprint_data["tracking"]["feasible"])
        self.assertTrue(sprint_data["tracking"]["uuv_comms_linked"])
        self.assertFalse(sprint_data["tracking"]["archetype_feasibility"]["usv"]["feasible"])
        self.assertEqual(sprint_data["effector"]["outcome"]["status"], "NEUTRALIZED")
        self.assertGreater(sprint_data["sub_trajectory"][-1]["x_km"], 1.0)
        self.assertGreater(
            sprint_data["effector"]["loiter_tier_counts"][0],
            sprint_data["effector"]["loiter_tier_counts"][-1],
        )

    def test_root_serves_html(self) -> None:
        status, body = _asgi_request("GET", "/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("Hybrid Fleet", html)
        self.assertIn('href="/briefing"', html)
        self.assertIn('target="_blank"', html)

    def test_briefing_serves_slide_deck(self) -> None:
        status, body = _asgi_request("GET", "/briefing")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("Process Briefing", html)
        self.assertIn("Open for Critique", html)
        self.assertIn("ASM-028", html)


if __name__ == "__main__":
    unittest.main()

