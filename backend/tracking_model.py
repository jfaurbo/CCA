"""Stage 1b behind-picket tracking distribution, feasibility, AOU, and handoff engine.

Pure Python calculation module cleanly separated from HTTP/web transport.
Range, endurance, fuel/battery limits, and weapon/engagement mechanics are
explicitly deferred to Stage 2+ [ASM-008].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    ACTIVE_SONAR_SPRINT_FACTOR,
    C2_CUE_LATENCY_S,
    DEFAULT_D_PROSECUTE_KM,
    DEFAULT_R0_AOU_KM,
    DEFAULT_TRACKER_ARCHETYPE_ID,
    HELO_DIP_CYCLE_S,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
    STATIC_SENSOR_MIN_DWELL_S,
    TRACKER_ARCHETYPES,
    UUV_COMM_SURFACE_S,
    UUV_MIN_LEG_DWELL_S,
)
from backend.barrier_model import BarrierResult, ModelWarning


@dataclass(frozen=True)
class TrackingInput:
    """Stage 1b behind-picket prosecution and archetype parameter overrides."""

    archetype_id: str = DEFAULT_TRACKER_ARCHETYPE_ID
    d_prosecute_km: float = DEFAULT_D_PROSECUTE_KM.value  # [ASM-013, ASM-014]
    r0_aou_km: float = DEFAULT_R0_AOU_KM.value  # [ASM-011]
    # Optional per-archetype overrides (None => use preset default)
    v_sprint_knots: float | None = None
    v_track_knots: float | None = None
    r_track_km: float | None = None
    n_station: int | None = None
    standby_offset_km: float | None = None


@dataclass(frozen=True)
class ArchetypeFeasibility:
    """Dynamic kinematic feasibility evaluation for a single tracking archetype [ASM-010]."""

    archetype_id: str
    name: str
    short_name: str
    mode: str
    sensor_type: str
    speculative: bool
    assumption_id: str
    feasible: bool
    reason: str
    max_feasible_v_sub_knots: float
    r_track_eff_km: float


@dataclass(frozen=True)
class StationNode:
    """Auto-placed behind-picket station or UUV field cell."""

    id: str
    x_km: float
    y_km: float
    col: int
    row: int
    is_responder: bool = False


@dataclass(frozen=True)
class RelayEvent:
    """Timed prosecution leg, dip, buoy drop, rocket splash, or UUV relay/comm-surface event."""

    asset_id: str
    kind: str  # "uuv_relay" | "sonobuoy" | "rocket_splash" | "helo_dip"
    tier_index: int
    x_km: float
    y_km: float
    r_bubble_km: float
    t_launch_s: float
    t_acquire_s: float
    t_release_s: float
    t_surface_end_s: float | None = None  # Populated for UUV comm-surface pop-up [ASM-014]


@dataclass(frozen=True)
class TrackingResult:
    """Complete Stage 1b feasibility, behind-picket distribution, AOU, and handoff result."""

    archetype_id: str
    archetype_name: str
    mode: str
    sensor_type: str
    speculative: bool
    assumption_id: str
    # Active resolved parameters
    d_prosecute_km: float
    y_prosecute_start_km: float
    y_prosecute_end_km: float
    r0_aou_km: float
    v_sprint_knots: float
    v_track_knots: float
    r_track_nom_km: float
    r_track_eff_km: float
    n_station: int
    standby_offset_km: float
    # Feasibility across all 6 archetypes [ASM-010]
    feasible: bool
    feasibility_reason: str
    archetype_feasibility: dict[str, ArchetypeFeasibility]
    # Handoff & AOU evaluation [ASM-011, ASM-012]
    handoff_pass: bool
    handoff_status: str  # "PASS" | "FAIL_LATE_ARRIVAL" | "FAIL_NO_BARRIER_CUE" | "FAIL_INFEASIBLE_SPEED"
    handoff_summary: str
    t_cue_s: float
    t_arrive_s: float
    t_handoff_s: float
    handoff_margin_s: float
    handoff_x_km: float
    handoff_y_km: float
    r_aou_at_handoff_km: float
    r_aou_at_exit_km: float
    # Automated behind-picket distribution [ASM-013, ASM-014, ASM-015]
    lateral_columns: int
    relay_tiers: int
    total_tracking_assets: int
    expendable_rounds_or_buoys: int
    field_density_per_1000km2: float
    uuv_leg_dwell_min: float | None
    uuv_comm_surface_min: float | None
    # Coordinates for 2D animation
    responder_station_id: str | None
    launch_x_km: float
    launch_y_km: float
    stations: list[StationNode]
    stations_truncated: bool
    relay_events: list[RelayEvent]
    # Stage 1b placeholder tracking cost [ASM-016]
    tracking_cost_usd: float
    tracking_cost_breakdown: str
    # Stage 1b warnings
    warnings: list[ModelWarning]

    def to_dict(self) -> dict[str, Any]:
        """Serialize tracking result for JSON API transport."""
        return asdict(self)


def _resolve_archetype_params(
    archetype_id: str,
    overrides: TrackingInput | None = None,
) -> dict[str, float]:
    """Resolve parameter values for an archetype using defaults plus optional overrides."""
    spec = TRACKER_ARCHETYPES[archetype_id]
    p = spec["params"]
    use_overrides = overrides is not None and overrides.archetype_id == archetype_id
    return {
        "v_sprint_knots": (
            overrides.v_sprint_knots
            if use_overrides and overrides.v_sprint_knots is not None
            else p["v_sprint_knots"].value
        ),
        "v_track_knots": (
            overrides.v_track_knots
            if use_overrides and overrides.v_track_knots is not None
            else p["v_track_knots"].value
        ),
        "r_track_km": (
            overrides.r_track_km
            if use_overrides and overrides.r_track_km is not None
            else p["r_track_km"].value
        ),
        "n_station": int(
            overrides.n_station
            if use_overrides and overrides.n_station is not None
            else p["n_station"].value
        ),
        "standby_offset_km": (
            overrides.standby_offset_km
            if use_overrides and overrides.standby_offset_km is not None
            else p["standby_offset_km"].value
        ),
    }


def _effective_bubble_km(
    r_track_nom_km: float,
    sensor_type: str,
    sub_speed_mode: str,
    k_acoustic_sprint: float,
) -> float:
    """Apply Stage 1b acoustic bubble factor based on sensor mode and sub speed [ASM-009]."""
    if sub_speed_mode != "sprint":
        return r_track_nom_km
    if sensor_type == "active":
        return r_track_nom_km * ACTIVE_SONAR_SPRINT_FACTOR  # [ASM-009]
    return r_track_nom_km * k_acoustic_sprint  # [ASM-009]


def evaluate_archetype_feasibility(
    archetype_id: str,
    v_sub_knots: float,
    sub_speed_mode: str,
    k_acoustic_sprint: float,
    overrides: TrackingInput | None = None,
) -> ArchetypeFeasibility:
    """Evaluate dynamic kinematic feasibility for an archetype at active v_sub [ASM-010]."""
    spec = TRACKER_ARCHETYPES[archetype_id]
    params = _resolve_archetype_params(archetype_id, overrides)

    v_sprint_kt = params["v_sprint_knots"]
    v_track_kt = params["v_track_knots"]
    n_station = int(params["n_station"])
    r_track_eff_km = _effective_bubble_km(
        params["r_track_km"],
        spec["sensor_type"],
        sub_speed_mode,
        k_acoustic_sprint,
    )
    v_sub_km_s = (v_sub_knots * KNOTS_TO_KMH) / 3600.0
    v_sprint_km_s = (v_sprint_kt * KNOTS_TO_KMH) / 3600.0

    mode = spec["mode"]
    feasible = True
    reason = "Kinematically feasible"
    max_v_kt = 999.0

    if mode == "mobile_pacer":
        # Must out-sprint to intercept and pace without being outrun [ASM-010]
        max_v_kt = min(v_track_kt, max(0.0, v_sprint_kt - 0.1))
        if v_sprint_kt <= v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: sprint {v_sprint_kt:.1f} kt ≤ v_sub"
            )
        elif v_track_kt < v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: v_track {v_track_kt:.1f} kt < v_sub"
            )

    elif mode == "helo_dipping":
        # Multi-asset dipping sonar leapfrog sustain speed [ASM-010, ASM-013]
        hop_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_cycle_s = HELO_DIP_CYCLE_S + (hop_km / max(v_sprint_km_s, 1e-6))
        v_sustain_km_s = n_station * (hop_km / t_cycle_s)
        v_sustain_kt = (v_sustain_km_s * 3600.0) / KNOTS_TO_KMH
        max_v_kt = min(v_sprint_kt, v_sustain_kt)
        if v_sprint_kt <= v_sub_knots:
            feasible = False
            reason = f"Infeasible at {v_sub_knots:.1f} kt: dash {v_sprint_kt:.1f} kt ≤ v_sub"
        elif v_sustain_kt < v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: {n_station} helo(s) sustain "
                f"{v_sustain_kt:.1f} kt leapfrog < v_sub"
            )

    elif mode == "uuv_relay_field":
        # Relay field uses calculated density (no slow-UUV overtake), needs min leg dwell [ASM-010, ASM-014]
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        max_v_kt = ((leg_chord_km / (UUV_MIN_LEG_DWELL_S / 3600.0)) / KNOTS_TO_KMH)
        if t_dwell_s < UUV_MIN_LEG_DWELL_S:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: UUV leg dwell "
                f"{t_dwell_s / 60.0:.1f}m < {UUV_MIN_LEG_DWELL_S / 60.0:.1f}m min"
            )

    elif mode in ("air_sonobuoy", "rocket_sensor"):
        # High-speed insertion must exceed 3x v_sub and yield min sensor dwell [ASM-010]
        leg_chord_km = OVERLAP_SPACING_FACTOR * r_track_eff_km
        t_dwell_s = leg_chord_km / max(v_sub_km_s, 1e-9)
        max_by_speed = v_sprint_kt / 3.0
        max_by_dwell = (leg_chord_km / (STATIC_SENSOR_MIN_DWELL_S / 3600.0)) / KNOTS_TO_KMH
        max_v_kt = min(max_by_speed, max_by_dwell)
        if v_sprint_kt <= 3.0 * v_sub_knots:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: insertion {v_sprint_kt:.0f} kt "
                f"≤ 3× v_sub"
            )
        elif t_dwell_s < STATIC_SENSOR_MIN_DWELL_S:
            feasible = False
            reason = (
                f"Infeasible at {v_sub_knots:.1f} kt: sensor dwell "
                f"{t_dwell_s / 60.0:.1f}m < {STATIC_SENSOR_MIN_DWELL_S / 60.0:.1f}m min"
            )

    return ArchetypeFeasibility(
        archetype_id=archetype_id,
        name=spec["name"],
        short_name=spec["short_name"],
        mode=mode,
        sensor_type=spec["sensor_type"],
        speculative=spec["speculative"],
        assumption_id=spec["assumption_id"],
        feasible=feasible,
        reason=reason,
        max_feasible_v_sub_knots=max_v_kt,
        r_track_eff_km=r_track_eff_km,
    )


def _solve_2d_intercept_time_s(
    launch_x_km: float,
    launch_y_km: float,
    x_track_km: float,
    y_entry_km: float,
    v_sub_km_s: float,
    v_sprint_km_s: float,
    t_cue_s: float,
) -> float:
    """Solve exact constant-velocity 2D intercept time t_arrive_s >= t_cue_s [ASM-012]."""
    y_at_cue = y_entry_km + v_sub_km_s * t_cue_s
    dx = x_track_km - launch_x_km
    dy = y_at_cue - launch_y_km
    dist_sq = dx * dx + dy * dy
    if dist_sq <= 1e-12:
        return t_cue_s

    if v_sprint_km_s <= v_sub_km_s:
        # Cannot overtake moving track; return time to reach initial cue datum for failed visual
        return t_cue_s + math.hypot(x_track_km - launch_x_km, y_entry_km - launch_y_km) / max(
            v_sprint_km_s, 1e-6
        )

    # (v_sub^2 - v_sprint^2) * tau^2 + (2 * dy * v_sub) * tau + (dx^2 + dy^2) = 0
    a = (v_sub_km_s * v_sub_km_s) - (v_sprint_km_s * v_sprint_km_s)  # strictly negative
    b = 2.0 * dy * v_sub_km_s
    c = dist_sq
    disc = max(0.0, (b * b) - (4.0 * a * c))
    tau = (-b - math.sqrt(disc)) / (2.0 * a)
    return t_cue_s + max(0.0, tau)


def compute_aou_radius_km(r0_aou_km: float, v_sub_km_s: float, t_s: float) -> float:
    """Linear AOU growth from t=0 leading-edge detection [ASM-011].

    Formula: r_AOU(t) = r_0 + v_sub * t (for t >= 0; 0 prior to detection).
    """
    if t_s < 0.0:
        return 0.0
    return r0_aou_km + (v_sub_km_s * t_s)


def evaluate_tracking(
    barrier: BarrierResult,
    tracking_input: TrackingInput,
) -> TrackingResult:
    """Evaluate Stage 1b behind-picket tracking distribution, feasibility, AOU, and handoff."""
    arch_id = tracking_input.archetype_id
    if arch_id not in TRACKER_ARCHETYPES:
        raise ValueError(f"Unknown tracker archetype: {arch_id}")
    if tracking_input.d_prosecute_km <= 0.0:
        raise ValueError("d_prosecute_km must be strictly positive.")
    if tracking_input.r0_aou_km < 0.0:
        raise ValueError("r0_aou_km must be non-negative.")

    spec = TRACKER_ARCHETYPES[arch_id]
    params = _resolve_archetype_params(arch_id, tracking_input)

    v_sprint_kt = params["v_sprint_knots"]
    v_track_kt = params["v_track_knots"]
    r_track_nom_km = params["r_track_km"]
    n_station = int(params["n_station"])
    standby_offset_km = params["standby_offset_km"]

    v_sprint_km_s = (v_sprint_kt * KNOTS_TO_KMH) / 3600.0
    v_sub_knots = barrier.v_sub_knots
    v_sub_km_s = barrier.timeline.v_km_s
    w_km = barrier.inputs.corridor_width_km
    y_picket_km = barrier.timeline.y_picket_km
    y_entry_km = barrier.timeline.y_entry_km
    y_exit_km = barrier.timeline.y_exit_km
    x_track_km = barrier.timeline.x_track_km
    t_exp_s = barrier.timeline.t_exp_s
    d_prosecute_km = tracking_input.d_prosecute_km
    y_prosecute_start_km = y_picket_km
    y_prosecute_end_km = y_picket_km + d_prosecute_km

    # 1. Dynamic feasibility across ALL 6 archetypes [ASM-010]
    all_feasibility: dict[str, ArchetypeFeasibility] = {}
    for aid in TRACKER_ARCHETYPES:
        all_feasibility[aid] = evaluate_archetype_feasibility(
            archetype_id=aid,
            v_sub_knots=v_sub_knots,
            sub_speed_mode=barrier.sub_speed_mode,
            k_acoustic_sprint=barrier.inputs.k_acoustic_sprint,
            overrides=tracking_input if aid == arch_id else None,
        )

    active_feas = all_feasibility[arch_id]
    r_track_eff_km = active_feas.r_track_eff_km

    warnings: list[ModelWarning] = []
    if spec["speculative"]:
        warnings.append(
            ModelWarning(
                code="SPECULATIVE_HIGH_COST",
                severity="info",
                assumption_id="ASM-015",
                message=(
                    "Rocket-Delivered Sensor is tagged experimental/speculative and high-cost "
                    "[ASM-015]. Range/endurance and magazine limits are deferred to Stage 2 [ASM-008]."
                ),
            )
        )

    if not active_feas.feasible:
        warnings.append(
            ModelWarning(
                code="TRACKER_INFEASIBLE_AT_VSUB",
                severity="critical",
                assumption_id="ASM-010",
                message=(
                    f"{spec['name']}: {active_feas.reason}. Select a feasible archetype or "
                    f"adjust performance sliders to explore future tech thresholds."
                ),
            )
        )

    # 2. Automated behind-picket distribution & timeline event generation
    mode = spec["mode"]
    stations: list[StationNode] = []
    stations_truncated = False
    relay_events: list[RelayEvent] = []
    responder_station_id: str | None = None

    lateral_columns = n_station
    relay_tiers = 1
    total_tracking_assets = n_station
    expendable_count = 0
    uuv_leg_dwell_min: float | None = None
    uuv_comm_surface_min: float | None = None

    t_cue_s = C2_CUE_LATENCY_S  # [ASM-012]
    t_arrive_s = 0.0
    t_handoff_s = 0.0
    launch_x_km = x_track_km
    launch_y_km = y_picket_km + standby_offset_km
    handoff_x_km = x_track_km
    handoff_y_km = y_entry_km

    if mode == "uuv_relay_field":
        # [ASM-014] Automated 2D UUV relay field density behind picket (no slow-UUV overtake)
        step_max_km = max(0.5, OVERLAP_SPACING_FACTOR * r_track_eff_km)
        n_cols = max(1, int(math.ceil(w_km / step_max_km)))
        field_depth_km = max(1.0, d_prosecute_km - standby_offset_km)
        n_rows = max(1, int(math.ceil(field_depth_km / step_max_km)))
        redundancy = max(1, n_station)

        lateral_columns = n_cols
        relay_tiers = n_rows
        total_tracking_assets = n_cols * n_rows * redundancy

        dx_cell = w_km / n_cols
        dy_cell = field_depth_km / n_rows
        y_field_top = y_picket_km + standby_offset_km

        # Identify column nearest to worst-case crossing saddle x_track_km
        track_col = min(range(n_cols), key=lambda c: abs(((c + 0.5) * dx_cell) - x_track_km))
        track_col_x = (track_col + 0.5) * dx_cell

        # Build relay chain events along the submarine's track column
        half_lat_err = abs(track_col_x - x_track_km)
        chord_half_km = math.sqrt(max(0.0, (r_track_eff_km**2) - (half_lat_err**2)))
        uuv_leg_dwell_min = ((2.0 * chord_half_km) / max(v_sub_km_s, 1e-9)) / 60.0
        uuv_comm_surface_min = UUV_COMM_SURFACE_S / 60.0

        for r in range(n_rows):
            cy = y_field_top + (r + 0.5) * dy_cell
            y_acq = cy - chord_half_km
            y_rel = cy + chord_half_km
            t_acq = (y_acq - y_entry_km) / v_sub_km_s
            t_rel = (y_rel - y_entry_km) / v_sub_km_s
            relay_events.append(
                RelayEvent(
                    asset_id=f"UUV-R{r + 1}C{track_col + 1}",
                    kind="uuv_relay",
                    tier_index=r,
                    x_km=track_col_x,
                    y_km=cy,
                    r_bubble_km=r_track_eff_km,
                    t_launch_s=t_acq,
                    t_acquire_s=t_acq,
                    t_release_s=t_rel,
                    t_surface_end_s=t_rel + UUV_COMM_SURFACE_S,  # [ASM-014] Pop-up comm-surface
                )
            )

        # Populate behind-picket UUV field node coordinates (cap visual list at 360 nodes if dense)
        total_cells = n_cols * n_rows
        if total_cells <= 360:
            for r in range(n_rows):
                cy = y_field_top + (r + 0.5) * dy_cell
                for c in range(n_cols):
                    cx = (c + 0.5) * dx_cell
                    stations.append(
                        StationNode(
                            id=f"UUV-R{r + 1}C{c + 1}",
                            x_km=cx,
                            y_km=cy,
                            col=c,
                            row=r,
                            is_responder=(c == track_col),
                        )
                    )
        else:
            stations_truncated = True
            col_stride = max(1, int(math.ceil(n_cols / 20)))
            row_stride = max(1, int(math.ceil(n_rows / 14)))
            sampled_cols = sorted(set(list(range(0, n_cols, col_stride)) + [track_col]))
            sampled_rows = sorted(set(list(range(0, n_rows, row_stride)) + [0, n_rows - 1]))
            for r in sampled_rows:
                cy = y_field_top + (r + 0.5) * dy_cell
                for c in sampled_cols:
                    cx = (c + 0.5) * dx_cell
                    stations.append(
                        StationNode(
                            id=f"UUV-R{r + 1}C{c + 1}",
                            x_km=cx,
                            y_km=cy,
                            col=c,
                            row=r,
                            is_responder=(c == track_col),
                        )
                    )

        # First-tier UUV acquires as submarine enters row 0 bubble
        first_leg = relay_events[0]
        responder_station_id = first_leg.asset_id
        launch_x_km = first_leg.x_km
        launch_y_km = first_leg.y_km
        t_cue_s = 0.0  # Pre-positioned field requires no dispatch sprint
        t_arrive_s = max(0.0, first_leg.t_acquire_s)
        t_handoff_s = t_arrive_s
        handoff_x_km = x_track_km
        handoff_y_km = y_entry_km + v_sub_km_s * t_handoff_s

        tracking_cost_usd = total_tracking_assets * spec["unit_cost_usd"]  # [ASM-016]
        tracking_cost_breakdown = (
            f"{n_cols}×{n_rows} field"
            + (f" (×{redundancy})" if redundancy > 1 else "")
            + f" · {total_tracking_assets} UUVs"
        )

    else:
        # Uniform lateral behind-picket stationing across corridor width W [ASM-013, ASM-015]
        dx_stn = w_km / max(1, n_station)
        y_stn = y_picket_km + standby_offset_km
        for i in range(n_station):
            sx = (i + 0.5) * dx_stn
            stations.append(
                StationNode(
                    id=f"{spec['short_name'].split()[0].upper()}-{i + 1:02d}",
                    x_km=sx,
                    y_km=y_stn,
                    col=i,
                    row=0,
                    is_responder=False,
                )
            )

        # Pick nearest station to worst-case crossing saddle
        best_idx = min(range(len(stations)), key=lambda i: abs(stations[i].x_km - x_track_km))
        resp_stn = stations[best_idx]
        stations[best_idx] = StationNode(
            id=resp_stn.id,
            x_km=resp_stn.x_km,
            y_km=resp_stn.y_km,
            col=resp_stn.col,
            row=resp_stn.row,
            is_responder=True,
        )
        responder_station_id = resp_stn.id
        launch_x_km = resp_stn.x_km
        launch_y_km = resp_stn.y_km

        t_arrive_s = _solve_2d_intercept_time_s(
            launch_x_km=launch_x_km,
            launch_y_km=launch_y_km,
            x_track_km=x_track_km,
            y_entry_km=y_entry_km,
            v_sub_km_s=v_sub_km_s,
            v_sprint_km_s=v_sprint_km_s,
            t_cue_s=t_cue_s,
        )
        t_handoff_s = t_arrive_s
        handoff_x_km = x_track_km
        handoff_y_km = y_entry_km + v_sub_km_s * t_handoff_s

        # Build mode-specific downstream prosecution events across D_prosecute
        remaining_depth_km = max(0.0, y_prosecute_end_km - handoff_y_km)
        step_km = max(1.0, OVERLAP_SPACING_FACTOR * r_track_eff_km)

        if mode == "air_sonobuoy":
            # Blanket AOU at arrival + sequential sonobuoys along D_prosecute [ASM-013]
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s)
            aou_buoys = max(1, int(math.ceil(1.25 * ((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2))))
            track_tiers = max(1, int(math.ceil(remaining_depth_km / step_km)) + 1)
            relay_tiers = track_tiers
            expendable_count = aou_buoys + max(0, track_tiers - 1)
            total_tracking_assets = n_station

            for k in range(track_tiers):
                by = min(y_prosecute_end_km, handoff_y_km + k * step_km)
                t_sub_at_by = (by - y_entry_km) / v_sub_km_s
                t_deploy = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_by - 60.0)
                t_rel = (by + r_track_eff_km - y_entry_km) / v_sub_km_s
                relay_events.append(
                    RelayEvent(
                        asset_id=f"BUOY-{k + 1:02d}",
                        kind="sonobuoy",
                        tier_index=k,
                        x_km=x_track_km,
                        y_km=by,
                        r_bubble_km=r_track_eff_km,
                        t_launch_s=t_cue_s,
                        t_acquire_s=t_deploy,
                        t_release_s=t_rel,
                    )
                )
            tracking_cost_usd = (
                n_station * spec["unit_cost_usd"]
                + expendable_count * spec["expendable_unit_cost_usd"]
            )  # [ASM-016]
            tracking_cost_breakdown = f"{n_station} MPA + {expendable_count} buoys"

        elif mode == "rocket_sensor":
            # Sequential rocket-delivered static sensor splashes down D_prosecute [ASM-015]
            r_aou_arr = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_arrive_s)
            aou_salvo = max(1, int(math.ceil((r_aou_arr / max(r_track_eff_km, 0.5)) ** 2)))
            track_tiers = max(1, int(math.ceil(remaining_depth_km / step_km)) + 1)
            relay_tiers = track_tiers
            expendable_count = aou_salvo + max(0, track_tiers - 1)
            total_tracking_assets = n_station

            for k in range(track_tiers):
                sy = min(y_prosecute_end_km, handoff_y_km + k * step_km)
                t_sub_at_sy = (sy - y_entry_km) / v_sub_km_s
                t_splash = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_sy - 30.0)
                flight_s = math.hypot(x_track_km - launch_x_km, sy - launch_y_km) / max(
                    v_sprint_km_s, 1e-6
                )
                t_rel = (sy + r_track_eff_km - y_entry_km) / v_sub_km_s
                relay_events.append(
                    RelayEvent(
                        asset_id=f"RKT-{k + 1:02d}",
                        kind="rocket_splash",
                        tier_index=k,
                        x_km=x_track_km,
                        y_km=sy,
                        r_bubble_km=r_track_eff_km,
                        t_launch_s=max(t_cue_s, t_splash - flight_s),
                        t_acquire_s=t_splash,
                        t_release_s=t_rel,
                    )
                )
            tracking_cost_usd = (
                n_station * spec["unit_cost_usd"]
                + expendable_count * spec["expendable_unit_cost_usd"]
            )  # [ASM-015, ASM-016]
            tracking_cost_breakdown = f"{n_station} launcher + {expendable_count} rounds"

        elif mode == "helo_dipping":
            # Multi-asset dipping sonar leapfrog points along D_prosecute [ASM-013]
            track_tiers = max(1, int(math.ceil(remaining_depth_km / step_km)) + 1)
            relay_tiers = track_tiers
            total_tracking_assets = n_station

            for k in range(track_tiers):
                dy_pos = min(y_prosecute_end_km, handoff_y_km + k * step_km)
                t_sub_at_dip = (dy_pos - y_entry_km) / v_sub_km_s
                t_dip_start = t_arrive_s if k == 0 else max(t_arrive_s, t_sub_at_dip - 45.0)
                t_dip_end = max(t_dip_start + HELO_DIP_CYCLE_S, (dy_pos + r_track_eff_km - y_entry_km) / v_sub_km_s)
                relay_events.append(
                    RelayEvent(
                        asset_id=f"DIP-{k + 1:02d}",
                        kind="helo_dip",
                        tier_index=k,
                        x_km=x_track_km,
                        y_km=dy_pos,
                        r_bubble_km=r_track_eff_km,
                        t_launch_s=t_cue_s,
                        t_acquire_s=t_dip_start,
                        t_release_s=t_dip_end,
                    )
                )
            tracking_cost_usd = n_station * spec["unit_cost_usd"]  # [ASM-016]
            tracking_cost_breakdown = f"{n_station} helo station(s) · {track_tiers} dips"

        else:
            # Continuous mobile pacer (USV or Crewed Surface / SSK) [ASM-013]
            relay_tiers = 1
            total_tracking_assets = n_station
            tracking_cost_usd = n_station * spec["unit_cost_usd"]  # [ASM-016]
            tracking_cost_breakdown = f"{n_station} stationed unit(s)"

    # 3. Handoff Pass/Fail Gate & AOU Metrics [ASM-011, ASM-012]
    r_aou_at_handoff_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_handoff_s)
    r_aou_at_exit_km = compute_aou_radius_km(tracking_input.r0_aou_km, v_sub_km_s, t_exp_s)
    handoff_margin_s = t_exp_s - t_handoff_s

    if barrier.has_coverage_gap or barrier.delta_x_min_km <= 0.0:
        handoff_pass = False
        handoff_status = "FAIL_NO_BARRIER_CUE"
        handoff_summary = "Handoff FAILED: Passive barrier coverage gap produced no t=0 cue."
    elif not active_feas.feasible:
        handoff_pass = False
        handoff_status = "FAIL_INFEASIBLE_SPEED"
        handoff_summary = f"Handoff FAILED: {active_feas.reason}."
    elif t_handoff_s > t_exp_s:
        handoff_pass = False
        handoff_status = "FAIL_LATE_ARRIVAL"
        late_min = abs(handoff_margin_s) / 60.0
        handoff_summary = (
            f"Handoff FAILED: Tracker arrives {late_min:.1f} min after barrier exit (t_exp). "
            f"AOU expands unchecked."
        )
        warnings.append(
            ModelWarning(
                code="HANDOFF_LATE_ARRIVAL",
                severity="critical",
                assumption_id="ASM-012",
                message=handoff_summary,
            )
        )
    else:
        handoff_pass = True
        handoff_status = "PASS"
        margin_min = handoff_margin_s / 60.0
        handoff_summary = (
            f"Handoff PASS: Acquired {margin_min:.1f} min before barrier exit "
            f"(r_AOU = {r_aou_at_handoff_km:.1f} km)."
        )

    area_km2 = max(1.0, w_km * d_prosecute_km)
    field_density_per_1000km2 = (total_tracking_assets / area_km2) * 1000.0

    return TrackingResult(
        archetype_id=arch_id,
        archetype_name=spec["name"],
        mode=mode,
        sensor_type=spec["sensor_type"],
        speculative=spec["speculative"],
        assumption_id=spec["assumption_id"],
        d_prosecute_km=d_prosecute_km,
        y_prosecute_start_km=y_prosecute_start_km,
        y_prosecute_end_km=y_prosecute_end_km,
        r0_aou_km=tracking_input.r0_aou_km,
        v_sprint_knots=v_sprint_kt,
        v_track_knots=v_track_kt,
        r_track_nom_km=r_track_nom_km,
        r_track_eff_km=r_track_eff_km,
        n_station=n_station,
        standby_offset_km=standby_offset_km,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        archetype_feasibility=all_feasibility,
        handoff_pass=handoff_pass,
        handoff_status=handoff_status,
        handoff_summary=handoff_summary,
        t_cue_s=t_cue_s,
        t_arrive_s=t_arrive_s,
        t_handoff_s=t_handoff_s,
        handoff_margin_s=handoff_margin_s,
        handoff_x_km=handoff_x_km,
        handoff_y_km=handoff_y_km,
        r_aou_at_handoff_km=r_aou_at_handoff_km,
        r_aou_at_exit_km=r_aou_at_exit_km,
        lateral_columns=lateral_columns,
        relay_tiers=relay_tiers,
        total_tracking_assets=total_tracking_assets,
        expendable_rounds_or_buoys=expendable_count,
        field_density_per_1000km2=field_density_per_1000km2,
        uuv_leg_dwell_min=uuv_leg_dwell_min,
        uuv_comm_surface_min=uuv_comm_surface_min,
        responder_station_id=responder_station_id,
        launch_x_km=launch_x_km,
        launch_y_km=launch_y_km,
        stations=stations,
        stations_truncated=stations_truncated,
        relay_events=relay_events,
        tracking_cost_usd=tracking_cost_usd,
        tracking_cost_breakdown=tracking_cost_breakdown,
        warnings=warnings,
    )


def tracking_state_at_time(
    barrier: BarrierResult,
    tracking: TrackingResult,
    t_s: float,
) -> dict[str, Any]:
    """Evaluate dynamic AOU radius, tracker intercept position, and UUV comm-surface state at t_s."""
    tl = barrier.timeline
    clamped_t = max(tl.t_start_s, min(tl.t_end_s, t_s))
    sub_y = tl.y_entry_km + tl.v_km_s * clamped_t

    has_cue = (not barrier.has_coverage_gap) and (barrier.delta_x_min_km > 0.0)
    if not has_cue or clamped_t < 0.0:
        aou_radius_km = 0.0
        aou_locked = False
    elif tracking.handoff_pass and clamped_t >= tracking.t_handoff_s:
        aou_radius_km = tracking.r_aou_at_handoff_km
        aou_locked = True
    else:
        aou_radius_km = compute_aou_radius_km(tracking.r0_aou_km, tl.v_km_s, clamped_t)
        aou_locked = False

    # Responder position for mobile/air/helo/rocket
    if tracking.mode == "uuv_relay_field":
        active_relays = []
        surfacing_relays = []
        for ev in tracking.relay_events:
            if has_cue and tracking.feasible and ev.t_acquire_s <= clamped_t <= ev.t_release_s:
                active_relays.append(ev.asset_id)
            elif (
                has_cue
                and tracking.feasible
                and ev.t_surface_end_s is not None
                and ev.t_release_s < clamped_t <= ev.t_surface_end_s
            ):
                surfacing_relays.append(ev.asset_id)
        return {
            "t_s": clamped_t,
            "aou_radius_km": aou_radius_km,
            "aou_locked": aou_locked,
            "tracker_phase": (
                "TRACKING_RELAY"
                if active_relays
                else ("COMM_SURFACE" if surfacing_relays else "STANDBY")
            ),
            "active_uuv_ids": active_relays,
            "surfacing_uuv_ids": surfacing_relays,
        }

    # Dispatched responder kinematics
    if not has_cue or clamped_t < tracking.t_cue_s:
        phase = "STANDBY"
        tx, ty = tracking.launch_x_km, tracking.launch_y_km
    elif clamped_t < tracking.t_arrive_s:
        phase = "TRANSITING"
        denom = max(1e-6, tracking.t_arrive_s - tracking.t_cue_s)
        frac = max(0.0, min(1.0, (clamped_t - tracking.t_cue_s) / denom))
        tx = tracking.launch_x_km + frac * (tracking.handoff_x_km - tracking.launch_x_km)
        ty = tracking.launch_y_km + frac * (tracking.handoff_y_km - tracking.launch_y_km)
    elif tracking.handoff_pass:
        phase = "TRACKING"
        tx = tl.x_track_km
        ty = min(tracking.y_prosecute_end_km, sub_y)
    else:
        phase = "FAILED_INTERCEPT"
        tx = tracking.handoff_x_km
        ty = tracking.handoff_y_km

    return {
        "t_s": clamped_t,
        "aou_radius_km": aou_radius_km,
        "aou_locked": aou_locked,
        "tracker_phase": phase,
        "tracker_x_km": tx,
        "tracker_y_km": ty,
    }
