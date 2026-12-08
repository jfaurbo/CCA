"""Thin FastAPI transport layer exposing Stage 1a + Stage 1b + Phase 1c.2 engines.

Keeps all physics, geometry, tracking, and effector math strictly inside
backend/barrier_model.py, backend/tracking_model.py, and backend/effector_model.py.
Serves the local browser UI from frontend/.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.assumptions import (
    DEFAULT_ALPHA,
    DEFAULT_ARRAY_LENGTH_M,
    DEFAULT_CORRIDOR_WIDTH_KM,
    DEFAULT_EFFECTOR_ARCHETYPE_ID,
    DEFAULT_ETA,
    DEFAULT_HEADING_UNCERTAINTY_DEG,
    DEFAULT_L_BASE_M,
    DEFAULT_PICKET_SPACING_KM,
    DEFAULT_R0_AOU_KM,
    DEFAULT_R_BASE_KM,
    DEFAULT_SUB_EXIT_HEADING_DEG,
    DEFAULT_T_ACQUIRE_MIN,
    DEFAULT_T_CUE_MIN,
    DEFAULT_T_INTERROGATE_MIN,
    DEFAULT_T_RECOVER_MIN,
    DEFAULT_TRACKER_ARCHETYPE_ID,
    DEFAULT_TRANSIT_DEPTH_KM,
    DEFAULT_V_QUIET_KNOTS,
    DEFAULT_V_SPRINT_SUB_KNOTS,
    get_parameter_schema,
)
from backend.barrier_model import BarrierInput, BarrierResult, evaluate_barrier, sub_position_at_time
from backend.effector_model import EffectorInput, EffectorResult, evaluate_effector
from backend.tracking_model import TrackingInput, TrackingResult, evaluate_tracking

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="Hybrid Fleet Capability Sizing Model — Phase 1c.2",
    version="0.6.0",
    description="Canonical 2-sensor passive barrier, agnostic leading trackers, C2 interrogation buffer, and two-stage effector API.",
)


class BarrierRequest(BaseModel):
    """Validated JSON payload for POST /api/evaluate (Stage 1a + 1b + Phase 1c.2)."""

    corridor_width_km: float = Field(default=DEFAULT_CORRIDOR_WIDTH_KM.value, gt=0.0, le=2000.0)
    transit_depth_km: float = Field(default=DEFAULT_TRANSIT_DEPTH_KM.value, gt=0.0, le=2000.0)
    picket_spacing_km: float = Field(default=DEFAULT_PICKET_SPACING_KM.value, gt=0.0, le=500.0)
    array_length_m: float = Field(default=DEFAULT_ARRAY_LENGTH_M.value, gt=0.0, le=10000.0)
    eta: float = Field(default=DEFAULT_ETA.value, ge=0.1, le=1.0)
    v_quiet_knots: float = Field(default=DEFAULT_V_QUIET_KNOTS.value, gt=0.0, le=50.0)
    r_base_km: float = Field(default=DEFAULT_R_BASE_KM.value, gt=0.0, le=500.0)
    l_base_m: float = Field(default=DEFAULT_L_BASE_M.value, gt=0.0, le=5000.0)
    alpha: float = Field(default=DEFAULT_ALPHA.value, ge=0.05, le=1.0)
    # Submarine speed toggle, straight-line evasive sprint on weapon entry & post-exit heading [ASM-009, ASM-030]
    sub_speed_mode: Literal["quiet", "sprint"] = Field(default="quiet")
    v_sprint_sub_knots: float = Field(default=DEFAULT_V_SPRINT_SUB_KNOTS.value, gt=0.0, le=50.0)
    heading_uncertainty_deg: float = Field(default=DEFAULT_HEADING_UNCERTAINTY_DEG.value, ge=0.0, le=45.0)
    sub_exit_heading_deg: float = Field(default=DEFAULT_SUB_EXIT_HEADING_DEG.value, ge=-45.0, le=45.0)
    # Shared cueing, acquisition, C2 interrogation, recovery & active tracker [ASM-010..034]
    r0_aou_km: float = Field(default=DEFAULT_R0_AOU_KM.value, ge=0.0, le=50.0)
    t_cue_min: float = Field(default=DEFAULT_T_CUE_MIN.value, ge=0.0, le=60.0)
    t_acquire_min: float = Field(default=DEFAULT_T_ACQUIRE_MIN.value, gt=0.0, le=60.0)
    t_interrogate_min: float = Field(default=DEFAULT_T_INTERROGATE_MIN.value, ge=0.0, le=120.0)
    t_recover_min: float = Field(default=DEFAULT_T_RECOVER_MIN.value, gt=0.0, le=120.0)
    tracker_archetype: str = Field(default=DEFAULT_TRACKER_ARCHETYPE_ID)
    tracker_v_sprint_knots: float | None = Field(default=None, gt=0.0, le=5000.0)
    tracker_v_track_knots: float | None = Field(default=None, ge=0.0, le=100.0)
    tracker_r_track_km: float | None = Field(default=None, gt=0.0, le=100.0)
    tracker_r_comms_km: float | None = Field(default=None, gt=0.0, le=200.0)
    tracker_standby_offset_km: float | None = Field(default=None, ge=0.0, le=1000.0)
    # Two-stage delivered effectors (Torpedo, Depth Charge) & Loitering Munition [ASM-022..034]
    effector_archetype: str = Field(default=DEFAULT_EFFECTOR_ARCHETYPE_ID)
    effector_delivery_mode: str | None = Field(default=None)
    effector_v_delivery_knots: float | None = Field(default=None, gt=0.0, le=5000.0)
    effector_delivery_offset_km: float | None = Field(default=None, ge=0.0, le=500.0)
    effector_r_delivery_km: float | None = Field(default=None, gt=0.0, le=1000.0)
    effector_r_launch_km: float | None = Field(default=None, ge=0.0, le=500.0)
    effector_r_engage_km: float | None = Field(default=None, gt=0.0, le=200.0)
    effector_r_reach_km: float | None = Field(default=None, gt=0.0, le=200.0)  # Backwards-compat alias
    effector_v_weapon_knots: float | None = Field(default=None, ge=0.0, le=3000.0)
    effector_t_kill_min: float | None = Field(default=None, gt=0.0, le=120.0)
    effector_p_eff: float | None = Field(default=None, gt=0.0, le=1.0)
    effector_r_loiter_km: float | None = Field(default=None, gt=0.0, le=50.0)
    effector_v_loiter_knots: float | None = Field(default=None, gt=0.0, le=50.0)
    effector_r_comms_km: float | None = Field(default=None, gt=0.0, le=200.0)


def _build_sub_trajectory(
    barrier: BarrierResult,
    tracking: TrackingResult,
    effector: EffectorResult,
) -> list[dict[str, Any]]:
    """Build exact piecewise submarine waypoints (approach, barrier, post-exit turn, weapon-entry sprint)."""
    tl = barrier.timeline
    t_evade = effector.t_evade_start_s  # [ASM-009] Sprints only when weapon enters water / engages!
    t_end = tl.t_end_s
    if effector.outcome.engaged:
        t_end = max(t_end, effector.engagement_band.t_neutralized_s + 0.5 * effector.t_recover_s)
    elif tracking.handoff_pass:
        t_end = max(t_end, tracking.t_engage_auth_s + 180.0)

    key_times: list[float] = [tl.t_start_s, 0.0, tl.t_exp_s, t_end]
    if tracking.handoff_pass:
        for t_trk in (tracking.t_contact_s, tracking.t_handoff_s, tracking.t_engage_auth_s):
            if tl.t_start_s <= t_trk <= t_end:
                key_times.append(t_trk)
    if t_evade is not None and tl.t_start_s <= t_evade <= t_end:
        key_times.append(t_evade)
    if effector.outcome.engaged:
        t_neut = effector.engagement_band.t_neutralized_s
        if tl.t_start_s <= t_neut <= t_end:
            key_times.append(t_neut)

    unique_times: list[float] = []
    for t_val in sorted(key_times):
        if not unique_times or abs(t_val - unique_times[-1]) > 1e-4:
            unique_times.append(t_val)

    pts: list[dict[str, Any]] = []
    for t_val in unique_times:
        x_km, y_km = sub_position_at_time(barrier, t_val, t_evade_start_s=t_evade)
        evading = t_evade is not None and t_val >= t_evade - 1e-6
        pts.append(
            {
                "t_s": t_val,
                "x_km": x_km,
                "y_km": y_km,
                "speed_knots": barrier.v_evade_knots if evading else barrier.v_sub_knots,
                "evading": evading,
                "heading_deg": tl.sub_exit_heading_deg if t_val > tl.t_exp_s else 0.0,
            }
        )
    return pts


def _run_combined_evaluation(req: BarrierRequest) -> dict[str, Any]:
    """Execute canonical 2-sensor barrier + agnostic leading tracking + two-stage effector engines."""
    barrier_in = BarrierInput(
        corridor_width_km=req.corridor_width_km,
        transit_depth_km=req.transit_depth_km,
        picket_spacing_km=req.picket_spacing_km,
        array_length_m=req.array_length_m,
        eta=req.eta,
        v_quiet_knots=req.v_quiet_knots,
        r_base_km=req.r_base_km,
        l_base_m=req.l_base_m,
        alpha=req.alpha,
        sub_speed_mode=req.sub_speed_mode,
        v_sprint_sub_knots=req.v_sprint_sub_knots,
        heading_uncertainty_deg=req.heading_uncertainty_deg,
        sub_exit_heading_deg=req.sub_exit_heading_deg,
    )
    barrier_res = evaluate_barrier(barrier_in)

    tracking_in = TrackingInput(
        archetype_id=req.tracker_archetype,
        r0_aou_km=req.r0_aou_km,
        t_cue_min=req.t_cue_min,
        t_acquire_min=req.t_acquire_min,
        t_interrogate_min=req.t_interrogate_min,
        t_recover_min=req.t_recover_min,
        v_sprint_knots=req.tracker_v_sprint_knots,
        v_track_knots=req.tracker_v_track_knots,
        r_track_km=req.tracker_r_track_km,
        r_comms_km=req.tracker_r_comms_km,
        standby_offset_km=req.tracker_standby_offset_km,
    )
    tracking_res = evaluate_tracking(barrier_res, tracking_in)

    r_engage_override = (
        req.effector_r_engage_km
        if req.effector_r_engage_km is not None
        else req.effector_r_reach_km
    )
    effector_in = EffectorInput(
        effector_id=req.effector_archetype,
        delivery_mode=req.effector_delivery_mode,
        t_interrogate_min=req.t_interrogate_min,
        t_recover_min=req.t_recover_min,
        v_delivery_knots=req.effector_v_delivery_knots,
        delivery_offset_km=req.effector_delivery_offset_km,
        r_delivery_km=req.effector_r_delivery_km,
        r_launch_km=req.effector_r_launch_km,
        r_engage_km=r_engage_override,
        v_weapon_knots=req.effector_v_weapon_knots,
        t_kill_min=req.effector_t_kill_min,
        p_eff=req.effector_p_eff,
        r_loiter_km=req.effector_r_loiter_km,
        v_loiter_knots=req.effector_v_loiter_knots,
        r_comms_km=req.effector_r_comms_km,
    )
    effector_res = evaluate_effector(barrier_res, tracking_res, effector_in)

    payload = barrier_res.to_dict()
    sub_traj = _build_sub_trajectory(barrier_res, tracking_res, effector_res)
    payload["sub_trajectory"] = sub_traj
    if sub_traj and sub_traj[-1]["t_s"] > payload["timeline"]["t_end_s"]:
        payload["timeline"]["t_end_s"] = sub_traj[-1]["t_s"]
    payload["tracking"] = tracking_res.to_dict()
    payload["effector"] = effector_res.to_dict()
    return payload


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "stage": "1c.2"}


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    """Return parameter schema, bounds, tooltips, presets, and initial evaluation result."""
    schema = get_parameter_schema()
    initial_result = _run_combined_evaluation(BarrierRequest())
    return {
        "schema": schema,
        "initial_result": initial_result,
    }


@app.post("/api/evaluate")
def evaluate(request: BarrierRequest) -> dict[str, Any]:
    """Run the pure Python Stage 1a + Stage 1b + Phase 1c.2 calculation engine."""
    try:
        return _run_combined_evaluation(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    """Serve the local web frontend."""
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(index_path)


@app.get("/briefing")
def serve_briefing() -> FileResponse:
    """Serve the self-contained interactive Design-Process Briefing slide deck."""
    briefing_path = FRONTEND_DIR / "briefing.html"
    if not briefing_path.exists():
        raise HTTPException(status_code=404, detail="Frontend briefing.html not found.")
    return FileResponse(briefing_path)
