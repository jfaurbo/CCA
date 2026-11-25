"""Thin FastAPI transport layer exposing the Stage 1a + Stage 1b calculation engine.

Keeps all physics, geometry, tracking, and costing math strictly inside
backend/barrier_model.py and backend/tracking_model.py. Serves frontend/.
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
    DEFAULT_C_FIXED_USD,
    DEFAULT_C_PER_METER_USD,
    DEFAULT_CORRIDOR_WIDTH_KM,
    DEFAULT_D_PROSECUTE_KM,
    DEFAULT_ETA,
    DEFAULT_K_ACOUSTIC_SPRINT,
    DEFAULT_L_BASE_M,
    DEFAULT_NODE_COUNT,
    DEFAULT_R0_AOU_KM,
    DEFAULT_R_BASE_KM,
    DEFAULT_TRACKER_ARCHETYPE_ID,
    DEFAULT_TRANSIT_DEPTH_KM,
    DEFAULT_V_QUIET_KNOTS,
    DEFAULT_V_SPRINT_SUB_KNOTS,
    get_parameter_schema,
)
from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.tracking_model import TrackingInput, evaluate_tracking

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="Hybrid Fleet Costing Model — Stage 1b",
    version="0.2.0",
    description="First-principles passive detection barrier & behind-picket tracking simulation API.",
)


class BarrierRequest(BaseModel):
    """Validated JSON payload for POST /api/evaluate (Stage 1a + Stage 1b)."""

    corridor_width_km: float = Field(
        default=DEFAULT_CORRIDOR_WIDTH_KM.value,
        gt=0.0,
        le=2000.0,
    )
    transit_depth_km: float = Field(
        default=DEFAULT_TRANSIT_DEPTH_KM.value,
        gt=0.0,
        le=2000.0,
    )
    array_length_m: float = Field(
        default=DEFAULT_ARRAY_LENGTH_M.value,
        gt=0.0,
        le=10000.0,
    )
    node_count: int = Field(
        default=int(DEFAULT_NODE_COUNT.value),
        ge=1,
        le=200,
    )
    eta: float = Field(
        default=DEFAULT_ETA.value,
        ge=0.1,
        le=1.0,
    )
    v_quiet_knots: float = Field(
        default=DEFAULT_V_QUIET_KNOTS.value,
        gt=0.0,
        le=50.0,
    )
    c_fixed_usd: float = Field(
        default=DEFAULT_C_FIXED_USD.value,
        ge=0.0,
    )
    c_per_meter_usd: float = Field(
        default=DEFAULT_C_PER_METER_USD.value,
        ge=0.0,
    )
    r_base_km: float = Field(
        default=DEFAULT_R_BASE_KM.value,
        gt=0.0,
        le=500.0,
    )
    l_base_m: float = Field(
        default=DEFAULT_L_BASE_M.value,
        gt=0.0,
        le=5000.0,
    )
    alpha: float = Field(
        default=DEFAULT_ALPHA.value,
        ge=0.05,
        le=1.0,
    )
    # Stage 1b: Submarine speed toggle & acoustic multiplier [ASM-009]
    sub_speed_mode: Literal["quiet", "sprint"] = Field(default="quiet")
    v_sprint_sub_knots: float = Field(
        default=DEFAULT_V_SPRINT_SUB_KNOTS.value,
        gt=0.0,
        le=50.0,
    )
    k_acoustic_sprint: float = Field(
        default=DEFAULT_K_ACOUSTIC_SPRINT.value,
        ge=1.0,
        le=4.0,
    )
    # Stage 1b: Behind-picket prosecution & tracker archetype [ASM-010..016]
    d_prosecute_km: float = Field(
        default=DEFAULT_D_PROSECUTE_KM.value,
        gt=0.0,
        le=500.0,
    )
    r0_aou_km: float = Field(
        default=DEFAULT_R0_AOU_KM.value,
        ge=0.0,
        le=50.0,
    )
    tracker_archetype: str = Field(default=DEFAULT_TRACKER_ARCHETYPE_ID)
    tracker_v_sprint_knots: float | None = Field(default=None, gt=0.0, le=5000.0)
    tracker_v_track_knots: float | None = Field(default=None, ge=0.0, le=100.0)
    tracker_r_track_km: float | None = Field(default=None, gt=0.0, le=100.0)
    tracker_n_station: int | None = Field(default=None, ge=1, le=50)
    tracker_standby_offset_km: float | None = Field(default=None, ge=0.0, le=1000.0)


def _run_combined_evaluation(req: BarrierRequest) -> dict[str, Any]:
    """Execute Stage 1a barrier + Stage 1b tracking engine and merge outputs cleanly."""
    barrier_in = BarrierInput(
        corridor_width_km=req.corridor_width_km,
        transit_depth_km=req.transit_depth_km,
        array_length_m=req.array_length_m,
        node_count=req.node_count,
        eta=req.eta,
        v_quiet_knots=req.v_quiet_knots,
        c_fixed_usd=req.c_fixed_usd,
        c_per_meter_usd=req.c_per_meter_usd,
        r_base_km=req.r_base_km,
        l_base_m=req.l_base_m,
        alpha=req.alpha,
        sub_speed_mode=req.sub_speed_mode,
        v_sprint_sub_knots=req.v_sprint_sub_knots,
        k_acoustic_sprint=req.k_acoustic_sprint,
        min_downstream_depth_km=req.d_prosecute_km,
    )
    barrier_res = evaluate_barrier(barrier_in)

    tracking_in = TrackingInput(
        archetype_id=req.tracker_archetype,
        d_prosecute_km=req.d_prosecute_km,
        r0_aou_km=req.r0_aou_km,
        v_sprint_knots=req.tracker_v_sprint_knots,
        v_track_knots=req.tracker_v_track_knots,
        r_track_km=req.tracker_r_track_km,
        n_station=req.tracker_n_station,
        standby_offset_km=req.tracker_standby_offset_km,
    )
    tracking_res = evaluate_tracking(barrier_res, tracking_in)

    payload = barrier_res.to_dict()
    payload["tracking"] = tracking_res.to_dict()
    return payload


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "stage": "1b"}


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    """Return parameter schema, bounds, archetype presets, and initial Stage 1a+1b result."""
    schema = get_parameter_schema()
    initial_result = _run_combined_evaluation(BarrierRequest())
    return {
        "schema": schema,
        "initial_result": initial_result,
    }


@app.post("/api/evaluate")
def evaluate(request: BarrierRequest) -> dict[str, Any]:
    """Run the pure Python Stage 1a + Stage 1b calculation engine."""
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
