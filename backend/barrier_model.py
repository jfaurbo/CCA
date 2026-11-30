"""First-principles passive detection barrier & timeline calculation engine.

Pure Python calculation module with zero web/HTTP dependencies.
- Canonical 2-sensor picket unit cell (P-01, P-02) separated by d [ASM-017].
- Continuous submarine cavitation acoustic scaling above 13 kt [ASM-009].
- Supports deterministic post-exit submarine heading ψ ∈ [-Δψ, +Δψ] [ASM-030].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    COOKIE_CUTTER_PD_INSIDE,
    COOKIE_CUTTER_PD_OUTSIDE,
    DEFAULT_ALPHA,
    DEFAULT_ARRAY_LENGTH_M,
    DEFAULT_CORRIDOR_WIDTH_KM,
    DEFAULT_ETA,
    DEFAULT_HEADING_UNCERTAINTY_DEG,
    DEFAULT_L_BASE_M,
    DEFAULT_PICKET_SPACING_KM,
    DEFAULT_R_BASE_KM,
    DEFAULT_SUB_EXIT_HEADING_DEG,
    DEFAULT_TRANSIT_DEPTH_KM,
    DEFAULT_V_QUIET_KNOTS,
    DEFAULT_V_SPRINT_SUB_KNOTS,
    GAP_SPACING_TO_REFF_RATIO,
    KNOTS_TO_KMH,
    MIN_SPACING_TO_REFF_RATIO,
    compute_sub_acoustic_multiplier,
)


@dataclass(frozen=True)
class BarrierInput:
    """Deterministic canonical 2-sensor barrier input snapshot."""

    corridor_width_km: float = DEFAULT_CORRIDOR_WIDTH_KM.value  # [ASM-017]
    transit_depth_km: float = DEFAULT_TRANSIT_DEPTH_KM.value  # [ASM-019]
    picket_spacing_km: float = DEFAULT_PICKET_SPACING_KM.value  # [ASM-017]
    array_length_m: float = DEFAULT_ARRAY_LENGTH_M.value  # [ASM-003]
    eta: float = DEFAULT_ETA.value  # [ASM-005]
    v_quiet_knots: float = DEFAULT_V_QUIET_KNOTS.value  # [SIMP-001]
    r_base_km: float = DEFAULT_R_BASE_KM.value  # [ASM-003]
    l_base_m: float = DEFAULT_L_BASE_M.value  # [ASM-003]
    alpha: float = DEFAULT_ALPHA.value  # [ASM-003]
    # [ASM-009] Submarine Speed Toggle ("quiet" | "sprint") & evasive sprint speed
    sub_speed_mode: str = "quiet"
    v_sprint_sub_knots: float = DEFAULT_V_SPRINT_SUB_KNOTS.value
    # [ASM-030] Post-exit submarine heading & uncertainty cone
    heading_uncertainty_deg: float = DEFAULT_HEADING_UNCERTAINTY_DEG.value
    sub_exit_heading_deg: float = DEFAULT_SUB_EXIT_HEADING_DEG.value


@dataclass(frozen=True)
class NodePosition:
    """Planar 2D km placement of a canonical picket sensor node (centered around x=0)."""

    index: int
    label: str
    x_km: float
    y_km: float


@dataclass(frozen=True)
class OverlapLens:
    """Shaded intersection lens between P-01 and P-02 R_eff detection circles."""

    left_index: int
    right_index: int
    mid_x_km: float
    y_km: float
    chord_height_km: float
    lens_width_km: float


@dataclass(frozen=True)
class ModelWarning:
    """Structured model constraint or operational warning."""

    code: str
    severity: str  # "info" | "warning" | "critical"
    assumption_id: str
    message: str


@dataclass(frozen=True)
class TimelineSpec:
    """Kinematic timeline anchored at t=0 (leading-edge entry into R_eff)."""

    x_track_km: float
    saddle_left_index: int
    saddle_right_index: int
    y_picket_km: float
    y_start_km: float
    y_entry_km: float
    y_exit_km: float
    y_end_km: float
    sub_exit_heading_deg: float
    heading_uncertainty_deg: float
    v_km_h: float
    v_km_s: float
    v_evade_km_s: float
    t_start_s: float
    t_entry_s: float
    t_exit_s: float
    t_end_s: float
    t_exp_s: float
    t_exp_min: float
    t_exp_hours: float


@dataclass(frozen=True)
class BarrierResult:
    """Complete canonical 2-sensor passive barrier physics, geometry, and timeline output."""

    inputs: BarrierInput
    sub_speed_mode: str
    v_sub_knots: float
    v_evade_knots: float
    acoustic_multiplier: float
    # Detection physics
    r_nom_km: float
    r_eff_km: float
    pd_inside: float
    pd_outside: float
    array_gain_delta_db: float
    # Canonical 2-sensor barrier geometry [ASM-006, ASM-017]
    simulated_picket_nodes: int
    equivalent_corridor_nodes: int
    total_corridor_array_length_m: float
    d_raw_km: float
    d_km: float
    d_min_floor_km: float
    d_over_r_eff: float
    overlap_depth_km: float
    delta_x_min_km: float
    min_spacing_clamped: bool
    has_coverage_gap: bool
    nodes: list[NodePosition]
    overlap_lenses: list[OverlapLens]
    timeline: TimelineSpec
    warnings: list[ModelWarning]

    def to_dict(self) -> dict[str, Any]:
        """Convert result tree into plain JSON-serializable dictionaries."""
        return asdict(self)


def compute_nominal_range_km(
    array_length_m: float,
    r_base_km: float = DEFAULT_R_BASE_KM.value,
    l_base_m: float = DEFAULT_L_BASE_M.value,
    alpha: float = DEFAULT_ALPHA.value,
) -> float:
    """Compute nominal passive detection range R_nom from array length L [ASM-003]."""
    if array_length_m <= 0.0:
        raise ValueError("array_length_m must be strictly positive.")
    if r_base_km <= 0.0 or l_base_m <= 0.0:
        raise ValueError("r_base_km and l_base_m must be strictly positive.")
    return r_base_km * ((array_length_m / l_base_m) ** alpha)


def compute_effective_range_km(r_nom_km: float, eta: float) -> float:
    """Apply reduced-order confidence derating factor η [ASM-005]."""
    if not (0.0 < eta <= 1.0):
        raise ValueError("eta must be in (0.0, 1.0].")
    return eta * r_nom_km


def compute_worst_case_chord_km(r_eff_km: float, spacing_km: float) -> float:
    """Compute perpendicular minimum exposure chord Δx_min at saddle offset d/2 [ASM-006]."""
    half_d = spacing_km / 2.0
    radicand = (r_eff_km * r_eff_km) - (half_d * half_d)
    return 2.0 * math.sqrt(max(0.0, radicand))


def sub_position_at_time(
    barrier: BarrierResult,
    t_s: float,
    t_evade_start_s: float | None = None,
) -> tuple[float, float]:
    """Closed-form O(1) submarine (x_km, y_km) with post-exit heading ψ and evasive sprint [ASM-009, ASM-030].

    - For t <= t_exp: moves straight South along x = 0 at v_sub (or v_evade if locked inside barrier).
    - For t > t_exp: veers to post-exit heading ψ (radians from South) at v_sub (or v_evade once locked).
    """
    tl = barrier.timeline
    v0 = tl.v_km_s
    ve = tl.v_evade_km_s if t_evade_start_s is not None else v0
    psi_rad = math.radians(tl.sub_exit_heading_deg)
    sin_p = math.sin(psi_rad)
    cos_p = math.cos(psi_rad)

    if t_s <= tl.t_exp_s:
        # Straight South prior to/inside barrier
        if t_evade_start_s is not None and t_s > t_evade_start_s:
            y = tl.y_entry_km + v0 * t_evade_start_s + ve * (t_s - t_evade_start_s)
        else:
            y = tl.y_entry_km + v0 * t_s
        return (tl.x_track_km, y)

    # Position at t = t_exp (exit point)
    if t_evade_start_s is not None and tl.t_exp_s > t_evade_start_s:
        y_at_exit = tl.y_entry_km + v0 * t_evade_start_s + ve * (tl.t_exp_s - t_evade_start_s)
    else:
        y_at_exit = tl.y_exit_km

    # Distance traveled after t_exp along heading ψ
    if t_evade_start_s is None or t_s <= t_evade_start_s:
        dist_post = v0 * (t_s - tl.t_exp_s)
    elif t_evade_start_s <= tl.t_exp_s:
        dist_post = ve * (t_s - tl.t_exp_s)
    else:
        dist_post = v0 * (t_evade_start_s - tl.t_exp_s) + ve * (t_s - t_evade_start_s)

    return (tl.x_track_km + dist_post * sin_p, y_at_exit + dist_post * cos_p)


def evaluate_barrier(inputs: BarrierInput) -> BarrierResult:
    """Evaluate the canonical 2-sensor passive barrier physics and timeline model."""
    if inputs.corridor_width_km <= 0.0:
        raise ValueError("corridor_width_km must be strictly positive.")
    if inputs.transit_depth_km <= 0.0:
        raise ValueError("transit_depth_km must be strictly positive.")
    if inputs.picket_spacing_km <= 0.0:
        raise ValueError("picket_spacing_km must be strictly positive.")
    if inputs.v_quiet_knots <= 0.0 or inputs.v_sprint_sub_knots <= 0.0:
        raise ValueError("Submarine speeds must be strictly positive.")
    if inputs.sub_speed_mode not in ("quiet", "sprint"):
        raise ValueError("sub_speed_mode must be 'quiet' or 'sprint'.")

    warnings: list[ModelWarning] = []

    # 0. Active submarine speed & continuous cavitation acoustic curve [SIMP-001, ASM-009]
    v_sub_knots = (
        inputs.v_sprint_sub_knots if inputs.sub_speed_mode == "sprint" else inputs.v_quiet_knots
    )
    v_evade_knots = max(v_sub_knots, inputs.v_sprint_sub_knots)
    acoustic_multiplier = compute_sub_acoustic_multiplier(v_sub_knots)  # [ASM-009]

    # 1. Detection range physics [ASM-003, ASM-004, ASM-005, ASM-009]
    r_nom_quiet_km = compute_nominal_range_km(
        array_length_m=inputs.array_length_m,
        r_base_km=inputs.r_base_km,
        l_base_m=inputs.l_base_m,
        alpha=inputs.alpha,
    )
    r_nom_km = r_nom_quiet_km * acoustic_multiplier
    r_eff_km = compute_effective_range_km(r_nom_km=r_nom_km, eta=inputs.eta)
    array_gain_delta_db = 10.0 * math.log10(inputs.array_length_m / inputs.l_base_m)

    # 2. Spacing floor d >= 0.5 * R_eff and gap check d >= 2 * R_eff [ASM-006, ASM-017]
    d_raw_km = inputs.picket_spacing_km
    d_min_floor_km = MIN_SPACING_TO_REFF_RATIO * r_eff_km
    min_spacing_clamped = False
    if d_raw_km < d_min_floor_km:
        min_spacing_clamped = True
        d_km = d_min_floor_km
        warnings.append(
            ModelWarning(
                code="MIN_SPACING_CLAMPED",
                severity="warning",
                assumption_id="ASM-006",
                message=(
                    f"Requested spacing d={d_raw_km:.1f} km < 0.5·R_eff ({d_min_floor_km:.1f} km). "
                    f"Clamped to d={d_km:.1f} km to enforce minimum spacing floor."
                ),
            )
        )
    else:
        d_km = d_raw_km

    d_over_r_eff = d_km / r_eff_km if r_eff_km > 0.0 else float("inf")
    has_coverage_gap = d_km >= (GAP_SPACING_TO_REFF_RATIO * r_eff_km)
    if has_coverage_gap:
        warnings.append(
            ModelWarning(
                code="COVERAGE_GAP",
                severity="critical",
                assumption_id="ASM-006",
                message=(
                    f"Coverage gap detected: spacing d={d_km:.1f} km >= 2·R_eff "
                    f"({2.0 * r_eff_km:.1f} km). Submarine transits midpoint saddle undetected."
                ),
            )
        )

    # 3. Canonical 2-sensor picket placement centered at x = 0 [ASM-017]
    d_box_km = inputs.transit_depth_km
    y_picket_km = 0.35 * d_box_km
    nodes = [
        NodePosition(index=0, label="P-01", x_km=-d_km / 2.0, y_km=y_picket_km),
        NodePosition(index=1, label="P-02", x_km=+d_km / 2.0, y_km=y_picket_km),
    ]

    delta_x_min_km = compute_worst_case_chord_km(r_eff_km=r_eff_km, spacing_km=d_km)
    overlap_depth_km = max(0.0, (2.0 * r_eff_km) - d_km)

    overlap_lenses: list[OverlapLens] = []
    if d_km < (2.0 * r_eff_km):
        overlap_lenses.append(
            OverlapLens(
                left_index=0,
                right_index=1,
                mid_x_km=0.0,
                y_km=y_picket_km,
                chord_height_km=delta_x_min_km,
                lens_width_km=overlap_depth_km,
            )
        )

    # 4. Worst-case saddle crossing timeline anchored at t = 0
    x_track_km = 0.0
    v_km_h = v_sub_knots * KNOTS_TO_KMH
    v_km_s = v_km_h / 3600.0
    v_evade_km_s = (v_evade_knots * KNOTS_TO_KMH) / 3600.0
    t_exp_s = delta_x_min_km / v_km_s
    t_exp_min = t_exp_s / 60.0
    t_exp_hours = t_exp_s / 3600.0

    y_entry_km = y_picket_km - (delta_x_min_km / 2.0)
    y_exit_km = y_picket_km + (delta_x_min_km / 2.0)

    if y_entry_km < 0.0 or y_exit_km > d_box_km:
        margin_km = 0.15 * max(d_box_km, r_eff_km)
        y_start_km = min(0.0, y_entry_km - margin_km)
        y_end_km = max(d_box_km, y_exit_km + margin_km)
    else:
        y_start_km = 0.0
        y_end_km = d_box_km

    t_start_s = (y_start_km - y_entry_km) / v_km_s
    t_entry_s = 0.0
    t_exit_s = t_exp_s
    cos_p = max(0.5, math.cos(math.radians(inputs.sub_exit_heading_deg)))
    t_end_s = t_exp_s + max(0.0, (y_end_km - y_exit_km) / (v_km_s * cos_p))

    timeline = TimelineSpec(
        x_track_km=x_track_km,
        saddle_left_index=0,
        saddle_right_index=1,
        y_picket_km=y_picket_km,
        y_start_km=y_start_km,
        y_entry_km=y_entry_km,
        y_exit_km=y_exit_km,
        y_end_km=y_end_km,
        sub_exit_heading_deg=inputs.sub_exit_heading_deg,
        heading_uncertainty_deg=inputs.heading_uncertainty_deg,
        v_km_h=v_km_h,
        v_km_s=v_km_s,
        v_evade_km_s=v_evade_km_s,
        t_start_s=t_start_s,
        t_entry_s=t_entry_s,
        t_exit_s=t_exit_s,
        t_end_s=t_end_s,
        t_exp_s=t_exp_s,
        t_exp_min=t_exp_min,
        t_exp_hours=t_exp_hours,
    )

    equivalent_corridor_nodes = max(2, int(math.ceil(inputs.corridor_width_km / d_km)))
    total_corridor_array_length_m = equivalent_corridor_nodes * inputs.array_length_m

    return BarrierResult(
        inputs=inputs,
        sub_speed_mode=inputs.sub_speed_mode,
        v_sub_knots=v_sub_knots,
        v_evade_knots=v_evade_knots,
        acoustic_multiplier=acoustic_multiplier,
        r_nom_km=r_nom_km,
        r_eff_km=r_eff_km,
        pd_inside=COOKIE_CUTTER_PD_INSIDE,
        pd_outside=COOKIE_CUTTER_PD_OUTSIDE,
        array_gain_delta_db=array_gain_delta_db,
        simulated_picket_nodes=2,
        equivalent_corridor_nodes=equivalent_corridor_nodes,
        total_corridor_array_length_m=total_corridor_array_length_m,
        d_raw_km=d_raw_km,
        d_km=d_km,
        d_min_floor_km=d_min_floor_km,
        d_over_r_eff=d_over_r_eff,
        overlap_depth_km=overlap_depth_km,
        delta_x_min_km=delta_x_min_km,
        min_spacing_clamped=min_spacing_clamped,
        has_coverage_gap=has_coverage_gap,
        nodes=nodes,
        overlap_lenses=overlap_lenses,
        timeline=timeline,
        warnings=warnings,
    )


def submarine_state_at_time(result: BarrierResult, t_s: float) -> dict[str, Any]:
    """Compute submarine position and cookie-cutter detection state at simulation time t_s."""
    tl = result.timeline
    clamped_t = max(tl.t_start_s, min(tl.t_end_s, t_s))
    x_km, y_km = sub_position_at_time(result, clamped_t)

    if result.delta_x_min_km <= 0.0:
        detected = False
        status = "BYPASSED"
        elapsed_dwell_s = 0.0
        remaining_dwell_s = 0.0
    elif clamped_t < 0.0:
        detected = False
        status = "PRE_ENTRY"
        elapsed_dwell_s = 0.0
        remaining_dwell_s = tl.t_exp_s
    elif clamped_t <= tl.t_exp_s:
        detected = True
        status = "DETECTED"
        elapsed_dwell_s = clamped_t
        remaining_dwell_s = max(0.0, tl.t_exp_s - clamped_t)
    else:
        detected = False
        status = "CONTACT_LOST"
        elapsed_dwell_s = tl.t_exp_s
        remaining_dwell_s = 0.0

    return {
        "t_s": clamped_t,
        "x_km": x_km,
        "y_km": y_km,
        "detected": detected,
        "status": status,
        "elapsed_dwell_s": elapsed_dwell_s,
        "remaining_dwell_s": remaining_dwell_s,
    }
