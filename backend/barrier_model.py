"""First-principles passive detection barrier & timeline calculation engine.

Pure Python calculation module with zero web/HTTP dependencies. All hardcoded
constants and simplifications are tagged with their ASSUMPTIONS.md IDs.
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
    DEFAULT_C_FIXED_USD,
    DEFAULT_C_PER_METER_USD,
    DEFAULT_CORRIDOR_WIDTH_KM,
    DEFAULT_ETA,
    DEFAULT_K_ACOUSTIC_SPRINT,
    DEFAULT_L_BASE_M,
    DEFAULT_NODE_COUNT,
    DEFAULT_R_BASE_KM,
    DEFAULT_TRANSIT_DEPTH_KM,
    DEFAULT_V_QUIET_KNOTS,
    DEFAULT_V_SPRINT_SUB_KNOTS,
    GAP_SPACING_TO_REFF_RATIO,
    KNOTS_TO_KMH,
    MIN_SPACING_TO_REFF_RATIO,
)


@dataclass(frozen=True)
class BarrierInput:
    """Deterministic Stage 1a/1b barrier input snapshot (point estimates from ParamRange)."""

    corridor_width_km: float = DEFAULT_CORRIDOR_WIDTH_KM.value
    transit_depth_km: float = DEFAULT_TRANSIT_DEPTH_KM.value
    array_length_m: float = DEFAULT_ARRAY_LENGTH_M.value
    node_count: int = int(DEFAULT_NODE_COUNT.value)
    eta: float = DEFAULT_ETA.value  # [ASM-005]
    v_quiet_knots: float = DEFAULT_V_QUIET_KNOTS.value  # [SIMP-001]
    c_fixed_usd: float = DEFAULT_C_FIXED_USD.value  # [ASM-007]
    c_per_meter_usd: float = DEFAULT_C_PER_METER_USD.value  # [ASM-007]
    # [ASM-003] Passive array scaling constants (configurable for future sweeps)
    r_base_km: float = DEFAULT_R_BASE_KM.value
    l_base_m: float = DEFAULT_L_BASE_M.value
    alpha: float = DEFAULT_ALPHA.value
    # [ASM-009] Stage 1b Submarine Speed Toggle ("quiet" | "sprint")
    sub_speed_mode: str = "quiet"
    v_sprint_sub_knots: float = DEFAULT_V_SPRINT_SUB_KNOTS.value
    k_acoustic_sprint: float = DEFAULT_K_ACOUSTIC_SPRINT.value
    # Optional Stage 1b prosecution depth to ensure simulation timeline spans D_prosecute
    min_downstream_depth_km: float = 0.0


@dataclass(frozen=True)
class NodePosition:
    """Geographic (planar 2D km) placement of a homogeneous passive sensor node."""

    index: int
    label: str
    x_km: float
    y_km: float


@dataclass(frozen=True)
class OverlapLens:
    """Shaded intersection lens between two adjacent R_eff detection circles."""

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
    saddle_right_index: int | None
    y_picket_km: float
    y_start_km: float
    y_entry_km: float
    y_exit_km: float
    y_end_km: float
    v_km_h: float
    v_km_s: float
    t_start_s: float
    t_entry_s: float
    t_exit_s: float
    t_end_s: float
    t_exp_s: float
    t_exp_min: float
    t_exp_hours: float


@dataclass(frozen=True)
class BarrierResult:
    """Complete Stage 1a physics, geometry, timeline, and costing output."""

    inputs: BarrierInput
    # Speed mode & acoustic factor [SIMP-001, ASM-009]
    sub_speed_mode: str
    v_sub_knots: float
    acoustic_multiplier: float
    # Detection physics
    r_nom_km: float
    r_eff_km: float
    pd_inside: float
    pd_outside: float
    array_gain_delta_db: float
    # Barrier geometry
    requested_n: int
    effective_n: int
    max_allowed_n: int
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
    # Timeline
    timeline: TimelineSpec
    # Cost & hardware sizing
    cost_per_node_fixed_usd: float
    cost_per_node_array_usd: float
    cost_per_node_usd: float
    total_array_length_m: float
    total_barrier_cost_usd: float
    # Diagnostics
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
    """Compute nominal passive detection range R_nom from array length L [ASM-003].

    Formula: R_nom = R_base * (L / L_base) ** alpha
    """
    if array_length_m <= 0.0:
        raise ValueError("array_length_m must be strictly positive.")
    if r_base_km <= 0.0 or l_base_m <= 0.0:
        raise ValueError("r_base_km and l_base_m must be strictly positive.")
    return r_base_km * ((array_length_m / l_base_m) ** alpha)


def compute_effective_range_km(r_nom_km: float, eta: float) -> float:
    """Apply reduced-order confidence derating factor η [ASM-005].

    Formula: R_eff = eta * R_nom
    """
    if not (0.0 < eta <= 1.0):
        raise ValueError("eta must be in (0.0, 1.0].")
    return eta * r_nom_km


def compute_worst_case_chord_km(r_eff_km: float, spacing_km: float) -> float:
    """Compute perpendicular minimum exposure chord Δx_min at saddle offset d/2 [ASM-006].

    Formula: Δx_min = 2 * sqrt(max(0, R_eff^2 - (d/2)^2))
    """
    half_d = spacing_km / 2.0
    radicand = (r_eff_km * r_eff_km) - (half_d * half_d)
    return 2.0 * math.sqrt(max(0.0, radicand))


def evaluate_barrier(inputs: BarrierInput) -> BarrierResult:
    """Evaluate the complete Stage 1a passive barrier physics, geometry, and cost model."""
    if inputs.corridor_width_km <= 0.0:
        raise ValueError("corridor_width_km must be strictly positive.")
    if inputs.transit_depth_km <= 0.0:
        raise ValueError("transit_depth_km must be strictly positive.")
    if inputs.node_count < 1:
        raise ValueError("node_count must be at least 1.")
    if inputs.v_quiet_knots <= 0.0 or inputs.v_sprint_sub_knots <= 0.0:
        raise ValueError("Submarine speeds must be strictly positive.")
    if inputs.c_fixed_usd < 0.0 or inputs.c_per_meter_usd < 0.0:
        raise ValueError("Cost parameters must be non-negative.")
    if inputs.sub_speed_mode not in ("quiet", "sprint"):
        raise ValueError("sub_speed_mode must be 'quiet' or 'sprint'.")

    warnings: list[ModelWarning] = []

    # 0. Active submarine speed & passive acoustic multiplier [SIMP-001, ASM-009]
    if inputs.sub_speed_mode == "sprint":
        v_sub_knots = inputs.v_sprint_sub_knots  # [ASM-009]
        acoustic_multiplier = inputs.k_acoustic_sprint  # [ASM-009]
    else:
        v_sub_knots = inputs.v_quiet_knots  # [SIMP-001]
        acoustic_multiplier = 1.0  # [ASM-009]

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

    # 2. Barrier spacing and minimum spacing floor d >= 0.5 * R_eff [ASM-006]
    w_km = inputs.corridor_width_km
    d_km_box = inputs.transit_depth_km
    requested_n = int(inputs.node_count)
    d_raw_km = w_km / requested_n
    d_min_floor_km = MIN_SPACING_TO_REFF_RATIO * r_eff_km  # [ASM-006]
    max_allowed_n = max(1, int(math.floor(w_km / d_min_floor_km))) if d_min_floor_km > 0.0 else requested_n

    min_spacing_clamped = False
    if d_raw_km < d_min_floor_km:
        min_spacing_clamped = True
        effective_n = min(requested_n, max_allowed_n)
        d_layout_km = w_km / effective_n
        if d_layout_km < d_min_floor_km:
            # Only reachable if corridor width W itself is smaller than 0.5 * R_eff
            d_effective_km = d_min_floor_km
            warnings.append(
                ModelWarning(
                    code="CORRIDOR_NARROWER_THAN_FLOOR",
                    severity="warning",
                    assumption_id="ASM-006",
                    message=(
                        f"Corridor width W ({w_km:.1f} km) is narrower than the minimum "
                        f"spacing floor 0.5·R_eff ({d_min_floor_km:.2f} km). Holding N_eff=1 "
                        f"and clamping chord spacing to {d_effective_km:.2f} km."
                    ),
                )
            )
        else:
            d_effective_km = d_layout_km
            warnings.append(
                ModelWarning(
                    code="MIN_SPACING_CLAMPED",
                    severity="warning",
                    assumption_id="ASM-006",
                    message=(
                        f"Requested N={requested_n} yields raw spacing d={d_raw_km:.2f} km "
                        f"< 0.5·R_eff ({d_min_floor_km:.2f} km). Clamped to N_eff={effective_n} "
                        f"(d={d_effective_km:.2f} km) to enforce minimum spacing floor."
                    ),
                )
            )
    else:
        effective_n = requested_n
        d_layout_km = d_raw_km
        d_effective_km = d_raw_km

    d_over_r_eff = d_effective_km / r_eff_km if r_eff_km > 0.0 else float("inf")
    has_coverage_gap = d_effective_km >= (GAP_SPACING_TO_REFF_RATIO * r_eff_km)  # [ASM-006]
    if has_coverage_gap:
        warnings.append(
            ModelWarning(
                code="COVERAGE_GAP",
                severity="critical",
                assumption_id="ASM-006",
                message=(
                    f"Coverage gap detected: spacing d={d_effective_km:.2f} km >= "
                    f"2·R_eff ({2.0 * r_eff_km:.2f} km). Threat can transit midpoint saddle "
                    f"undetected (Δx_min = 0.0 km, t_exp = 0)."
                ),
            )
        )

    # 3. Linear picket node placement & overlap lenses [ASM-006]
    y_picket_km = d_km_box / 2.0
    nodes = [
        NodePosition(
            index=i,
            label=f"P-{i + 1:02d}",
            x_km=(i + 0.5) * d_layout_km,
            y_km=y_picket_km,
        )
        for i in range(effective_n)
    ]

    overlap_lenses: list[OverlapLens] = []
    if effective_n >= 2 and d_layout_km < (2.0 * r_eff_km):
        lens_chord_km = compute_worst_case_chord_km(r_eff_km=r_eff_km, spacing_km=d_layout_km)
        lens_width_km = max(0.0, (2.0 * r_eff_km) - d_layout_km)
        for i in range(effective_n - 1):
            mid_x = 0.5 * (nodes[i].x_km + nodes[i + 1].x_km)
            overlap_lenses.append(
                OverlapLens(
                    left_index=i,
                    right_index=i + 1,
                    mid_x_km=mid_x,
                    y_km=y_picket_km,
                    chord_height_km=lens_chord_km,
                    lens_width_km=lens_width_km,
                )
            )

    # 4. Worst-case crossing chord & transit exposure window [ASM-006, SIMP-001, ASM-009]
    if effective_n >= 2:
        saddle_left_index = (effective_n - 1) // 2
        saddle_right_index: int | None = saddle_left_index + 1
        x_track_km = 0.5 * (nodes[saddle_left_index].x_km + nodes[saddle_right_index].x_km)
    else:
        saddle_left_index = 0
        saddle_right_index = None
        x_track_km = min(w_km, nodes[0].x_km + (d_layout_km / 2.0))

    delta_x_min_km = compute_worst_case_chord_km(r_eff_km=r_eff_km, spacing_km=d_effective_km)
    overlap_depth_km = max(0.0, (2.0 * r_eff_km) - d_effective_km)

    v_km_h = v_sub_knots * KNOTS_TO_KMH
    v_km_s = v_km_h / 3600.0
    t_exp_s = delta_x_min_km / v_km_s
    t_exp_min = t_exp_s / 60.0
    t_exp_hours = t_exp_s / 3600.0

    y_entry_km = y_picket_km - (delta_x_min_km / 2.0)
    y_exit_km = y_picket_km + (delta_x_min_km / 2.0)

    # Ensure downstream box depth spans Stage 1b prosecution depth when supplied
    effective_box_bottom_km = max(d_km_box, y_picket_km + inputs.min_downstream_depth_km)

    if y_entry_km < 0.0 or y_exit_km > effective_box_bottom_km:
        margin_km = 0.15 * max(d_km_box, r_eff_km)
        y_start_km = min(0.0, y_entry_km - margin_km)
        y_end_km = max(effective_box_bottom_km, y_exit_km + margin_km)
        warnings.append(
            ModelWarning(
                code="DEPTH_EXCEEDED",
                severity="info",
                assumption_id="ASM-006",
                message=(
                    f"Exposure chord Δx_min ({delta_x_min_km:.1f} km) exceeds transit depth "
                    f"D ({d_km_box:.1f} km). Increase D to view full pre-entry and post-exit "
                    f"segments inside the water bounding box."
                ),
            )
        )
    else:
        y_start_km = 0.0
        y_end_km = effective_box_bottom_km

    t_start_s = (y_start_km - y_entry_km) / v_km_s
    t_entry_s = 0.0
    t_exit_s = t_exp_s
    t_end_s = (y_end_km - y_entry_km) / v_km_s

    timeline = TimelineSpec(
        x_track_km=x_track_km,
        saddle_left_index=saddle_left_index,
        saddle_right_index=saddle_right_index,
        y_picket_km=y_picket_km,
        y_start_km=y_start_km,
        y_entry_km=y_entry_km,
        y_exit_km=y_exit_km,
        y_end_km=y_end_km,
        v_km_h=v_km_h,
        v_km_s=v_km_s,
        t_start_s=t_start_s,
        t_entry_s=t_entry_s,
        t_exit_s=t_exit_s,
        t_end_s=t_end_s,
        t_exp_s=t_exp_s,
        t_exp_min=t_exp_min,
        t_exp_hours=t_exp_hours,
    )

    # 5. Parametric Cost Heuristic [ASM-007]
    cost_per_node_fixed_usd = inputs.c_fixed_usd
    cost_per_node_array_usd = inputs.c_per_meter_usd * inputs.array_length_m
    cost_per_node_usd = cost_per_node_fixed_usd + cost_per_node_array_usd
    total_array_length_m = effective_n * inputs.array_length_m
    total_barrier_cost_usd = effective_n * cost_per_node_usd

    return BarrierResult(
        inputs=inputs,
        sub_speed_mode=inputs.sub_speed_mode,
        v_sub_knots=v_sub_knots,
        acoustic_multiplier=acoustic_multiplier,
        r_nom_km=r_nom_km,
        r_eff_km=r_eff_km,
        pd_inside=COOKIE_CUTTER_PD_INSIDE,  # [ASM-004]
        pd_outside=COOKIE_CUTTER_PD_OUTSIDE,  # [ASM-004]
        array_gain_delta_db=array_gain_delta_db,
        requested_n=requested_n,
        effective_n=effective_n,
        max_allowed_n=max_allowed_n,
        d_raw_km=d_raw_km,
        d_km=d_effective_km,
        d_min_floor_km=d_min_floor_km,
        d_over_r_eff=d_over_r_eff,
        overlap_depth_km=overlap_depth_km,
        delta_x_min_km=delta_x_min_km,
        min_spacing_clamped=min_spacing_clamped,
        has_coverage_gap=has_coverage_gap,
        nodes=nodes,
        overlap_lenses=overlap_lenses,
        timeline=timeline,
        cost_per_node_fixed_usd=cost_per_node_fixed_usd,
        cost_per_node_array_usd=cost_per_node_array_usd,
        cost_per_node_usd=cost_per_node_usd,
        total_array_length_m=total_array_length_m,
        total_barrier_cost_usd=total_barrier_cost_usd,
        warnings=warnings,
    )


def submarine_state_at_time(result: BarrierResult, t_s: float) -> dict[str, Any]:
    """Compute submarine position and cookie-cutter detection state at simulation time t_s."""
    tl = result.timeline
    clamped_t = max(tl.t_start_s, min(tl.t_end_s, t_s))
    y_km = tl.y_entry_km + (tl.v_km_s * clamped_t)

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
        "x_km": tl.x_track_km,
        "y_km": y_km,
        "detected": detected,
        "status": status,
        "elapsed_dwell_s": elapsed_dwell_s,
        "remaining_dwell_s": remaining_dwell_s,
    }
