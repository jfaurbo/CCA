"""API contract tests for Phase 1c.2 FastAPI server (zero extra test dependencies)."""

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
    """Verify thin HTTP transport layer, tooltips schema, delivery presets, and trajectories."""

    def test_health_endpoint(self) -> None:
        status, body = _asgi_request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok", "stage": "1c.2"})

    def test_config_endpoint_returns_tooltips_agnostic_archetypes_and_delivery_presets(self) -> None:
        status, body = _asgi_request("GET", "/api/config")
        self.assertEqual(status, 200)
        data = json.loads(body)
        schema = data["schema"]
        self.assertEqual(len(schema["archetypes"]), 7)
        self.assertEqual(len(schema["effectors"]), 3)
        self.assertEqual(len(schema["delivery_presets"]), 6)
        self.assertIn("t_acquire_min", schema["sliders"])
        self.assertIn("t_interrogate_min", schema["sliders"])
        self.assertAlmostEqual(schema["sliders"]["t_interrogate_min"]["value"], 10.0, places=4)

        # Every global slider, tracker slider, and effector slider has a plain-language tooltip
        for spec in schema["sliders"].values():
            self.assertTrue(len(spec.get("tooltip", "")) > 20)
        for arch in schema["archetypes"].values():
            for p_spec in arch["params"].values():
                self.assertTrue(len(p_spec.get("tooltip", "")) > 20)
        for eff in schema["effectors"].values():
            for p_spec in eff["params"].values():
                self.assertTrue(len(p_spec.get("tooltip", "")) > 20)

        init = data["initial_result"]
        self.assertEqual(init["simulated_picket_nodes"], 2)
        self.assertEqual(init["effector"]["outcome"]["status"], "NEUTRALIZED")
        # Submarine stays at v_quiet (9 kt) at handoff & interrogation, sprinting only upon weapon entry
        t_evade = init["effector"]["t_evade_start_s"]
        for pt in init["sub_trajectory"]:
            if pt["t_s"] < t_evade - 1e-3:
                self.assertFalse(pt["evading"])
            elif pt["t_s"] >= t_evade + 1e-3:
                self.assertTrue(pt["evading"])

    def test_evaluate_endpoint_interrogation_delivery_and_legacy_compat(self) -> None:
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

        # Depth Charge with Rocket delivery preset + 12-min interrogation + angled turn
        status, body = _asgi_request(
            "POST",
            "/api/evaluate",
            json_body={
                "t_acquire_min": 3.0,
                "t_interrogate_min": 12.0,
                "sub_exit_heading_deg": -14.0,
                "tracker_archetype": "surface",
                "effector_archetype": "depth_charge",
                "effector_delivery_mode": "rocket",
            },
        )
        self.assertEqual(status, 200)
        dc_data = json.loads(body)
        self.assertTrue(dc_data["tracking"]["handoff_pass"])
        self.assertEqual(dc_data["tracking"]["responders_dispatched"], 2)
        self.assertAlmostEqual(dc_data["effector"]["v_delivery_knots"], 1200.0, places=4)
        self.assertEqual(dc_data["effector"]["outcome"]["status"], "NEUTRALIZED")

    def test_root_serves_html(self) -> None:
        status, body = _asgi_request("GET", "/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("Hybrid Fleet", html)
        self.assertIn("slider-t-interrogate", html)
        self.assertIn("ui-slider-tooltip", html)
        self.assertIn('href="/briefing"', html)

    def test_briefing_serves_slide_deck(self) -> None:
        status, body = _asgi_request("GET", "/briefing")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("Process Briefing", html)


if __name__ == "__main__":
    unittest.main()
