"""Phase 1c deterministic effectors, derived engagement band, and loitering munition field.

Pure Python calculation module with zero HTTP/web dependencies.
- Deterministic timeline playback with stochastic-ready P_eff outcome hooks [ASM-022].
- Unified NEUTRALIZED outcome [ASM-023].
- Engagement band dynamically anchored at tracking handoff y_handoff [ASM-024].
- Loitering munition field mirrors tapered UUV field with even peer re-spacing [ASM-021, ASM-026].
- Cost, Wave-2 subs, static mines, and endurance cutoffs deferred to Stage 2+ [ASM-007, ASM-008, ASM-027].
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from backend.assumptions import (
    DEFAULT_EFFECTOR_ARCHETYPE_ID,
    DEFAULT_T_RECOVER_MIN,
    EFFECTOR_ARCHETYPES,
    KNOTS_TO_KMH,
    OVERLAP_SPACING_FACTOR,
)
from backend.barrier_model import BarrierResult, ModelWarning
from backend.tracking_model import (
    AnimatedVehicle,
    TrackingResult,
    Waypoint,
    _solve_2d_intercept_time_s,
    compute_even_respace_spacing_km,
)


@dataclass(frozen=True)
class EffectorInput:
    """Phase 1c effector selection and per-archetype overrides."""

    effector_id: str = DEFAULT_EFFECTOR_ARCHETYPE_ID
    t_recover_min: float = DEFAULT_T_RECOVER_MIN.value  # [ASM-021, ASM-026]
    # Optional per-effector overrides (None => preset default)
    delivery_offset_km: float | None = None
    r_launch_km: float | None = None
    r_reach_km: float | None = None
    v_weapon_knots: float | None = None
    t_kill_min: float | None = None
    p_eff: float | None = None
    r_loiter_km: float | None = None
    v_loiter_knots: float | None = None


@dataclass(frozen=True)
class EffectorFeasibility:
    """Kinematic and launch-envelope feasibility for an effector archetype [ASM-010, ASM-025]."""

    effector_id: str
    name: str
    short_name: str
    mode: str
    platform_group_id: str
    assumption_id: str
    feasible: bool
    reason: str


@dataclass(frozen=True)
class EngagementBand:
    """Derived engagement depth band anchored at tracking handoff y_handoff [ASM-024]."""

    active: bool
    y_start_km: float
    y_end_km: float
    band_depth_km: float
    t_start_s: float
    t_neutralized_s: float
    total_engage_duration_s: float


@dataclass(frozen=True)
class EffectorOutcome:
    """Deterministic engagement outcome with stochastic-ready P_eff hooks [ASM-022, ASM-023]."""

    engaged: bool
    status: str  # "NEUTRALIZED" | "NO_TRACKING_HANDOFF" | "OUT_OF_ENVELOPE" | "INFEASIBLE_SPEED"
    summary: str
    stochastic_mode: str  # "deterministic" (hook for future Monte Carlo Bernoulli draws)
    p_eff_nominal: float
    p_eff_effective: float
    aou_basket_factor: float
    expected_shots: float | None
    shots_for_90pct: int | None


@dataclass(frozen=True)
class EffectorResult:
    """Complete Phase 1c effector feasibility, derived band, loitering field, and animation data."""

    effector_id: str
    effector_name: str
    mode: str
    platform_group_id: str  # [ASM-026] Co-location hook for future platform bundling
    assumption_id: str
    # Active resolved parameters
    delivery_offset_km: float
    r_launch_km: float
    r_reach_km: float
    v_weapon_knots: float
    t_kill_s: float
    t_recover_s: float
    r_loiter_km: float
    v_loiter_knots: float
    # Feasibility across all 4 effector archetypes
    feasible: bool
    feasibility_reason: str
    effector_feasibility: dict[str, EffectorFeasibility]
    # Derived engagement band & outcome
    engagement_band: EngagementBand
    outcome: EffectorOutcome
    # Delivery origin & geometry
    origin_x_km: float
    origin_y_km: float
    launch_distance_km: float
    max_envelope_km: float
    # Loitering munition field sizing & re-spacing [ASM-021, ASM-026]
    loiter_tier_counts: list[int]
    loiter_total_assets: int
    loiter_sizing_summary: str
    loiter_initial_spacing_km: float | None
    loiter_respaced_spacing_km: float | None
    # Animated Phase 1c vehicles (weapons, delivery origin, loitering units & re-spacing peers)
    vehicles: list[AnimatedVehicle]
    # Diagnostics
    warnings: list[ModelWarning]

    def to_dict(self) -> dict[str, Any]:
        """Serialize effector result for JSON API transport."""
        return asdict(self)


def _resolve_effector_params(
    effector_id: str,
    overrides: EffectorInput | None = None,
) -> dict[str, float]:
    """Resolve parameter values for an effector using defaults plus optional overrides."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    p = spec["params"]
    use_ov = overrides is not None and overrides.effector_id == effector_id

    def get_val(key: str, fallback: float = 0.0) -> float:
        if key not in p:
            return fallback
        ov = getattr(overrides, key, None) if use_ov else None
        return float(ov) if ov is not None else float(p[key].value)

    return {
        "delivery_offset_km": get_val("delivery_offset_km"),
        "r_launch_km": get_val("r_launch_km", 0.0),
        "r_reach_km": get_val("r_reach_km", 0.0),
        "v_weapon_knots": get_val("v_weapon_knots", 0.0),
        "t_kill_min": get_val("t_kill_min", 4.0),
        "p_eff": get_val("p_eff", 0.5),
        "r_loiter_km": get_val("r_loiter_km", 0.0),
        "v_loiter_knots": get_val("v_loiter_knots", 0.0),
    }


def evaluate_effector_feasibility(
    effector_id: str,
    barrier: BarrierResult,
    tracking: TrackingResult,
    overrides: EffectorInput | None = None,
) -> EffectorFeasibility:
    """Evaluate kinematic and envelope feasibility for an effector archetype [ASM-010, ASM-025]."""
    spec = EFFECTOR_ARCHETYPES[effector_id]
    params = _resolve_effector_params(effector_id, overrides)
    v_sub_kt = barrier.v_sub_knots
    mode = spec["mode"]

    feasible = True
    reason = "Feasible"

    if mode == "delivered_effector":
        v_w = params["v_weapon_knots"]
        if v_w <= v_sub_kt:
            feasible = False
            reason = f"Infeasible at {v_sub_kt:.1f} kt: v_weapon {v_w:.0f} kt ≤ v_sub"
        else:
            origin_y = barrier.timeline.y_picket_km + params["delivery_offset_km"]
            origin_x = -min(10.0, max(3.5, 0.35 * params["delivery_offset_km"])) if params["delivery_offset_km"] > 0 else -3.5
            dist_km = math.hypot(tracking.handoff_x_km - origin_x, tracking.handoff_y_km - origin_y)
            max_env = params["r_launch_km"] + params["r_reach_km"]
            if dist_km > max_env:
                feasible = False
                reason = f"Out of envelope: origin {dist_km:.1f} km > R_launch+R_reach ({max_env:.1f} km)"
    elif mode == "loitering_field":
        # Loitering field converges locally (no long-range overtake); needs >= 1.5 min dwell inside R_loiter
        v_sub_km_s = barrier.timeline.v_km_s
        dwell_s = (OVERLAP_SPACING_FACTOR * params["r_loiter_km"]) / max(v_sub_km_s, 1e-9)
        if dwell_s < 90.0:
            feasible = False
            reason = f"Infeasible at {v_sub_kt:.1f} kt: activation dwell {dwell_s / 60.0:.1f}m < 1.5m"

    return EffectorFeasibility(
        effector_id=effector_id,
        name=spec["name"],
        short_name=spec["short_name"],
        mode=mode,
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        feasible=feasible,
        reason=reason,
    )


def evaluate_effector(
    barrier: BarrierResult,
    tracking: TrackingResult,
    effector_input: EffectorInput,
) -> EffectorResult:
    """Evaluate Phase 1c deterministic effector engagement, derived band, and loitering field."""
    eff_id = effector_input.effector_id
    if eff_id not in EFFECTOR_ARCHETYPES:
        raise ValueError(f"Unknown effector archetype: {eff_id}")
    if effector_input.t_recover_min <= 0.0:
        raise ValueError("t_recover_min must be strictly positive.")

    spec = EFFECTOR_ARCHETYPES[eff_id]
    params = _resolve_effector_params(eff_id, effector_input)
    mode = spec["mode"]

    delivery_offset_km = params["delivery_offset_km"]
    r_launch_km = params["r_launch_km"]
    r_reach_km = params["r_reach_km"]
    v_weapon_kt = params["v_weapon_knots"]
    t_kill_s = params["t_kill_min"] * 60.0
    p_eff_nom = max(0.05, min(0.99, params["p_eff"]))
    r_loiter_km = params["r_loiter_km"]
    v_loiter_kt = params["v_loiter_knots"]
    t_recover_s = effector_input.t_recover_min * 60.0

    # Evaluate feasibility across all 4 effectors
    all_feas: dict[str, EffectorFeasibility] = {
        eid: evaluate_effector_feasibility(
            effector_id=eid,
            barrier=barrier,
            tracking=tracking,
            overrides=effector_input if eid == eff_id else None,
        )
        for eid in EFFECTOR_ARCHETYPES
    }
    active_feas = all_feas[eff_id]

    tl = barrier.timeline
    v_sub_km_s = tl.v_km_s
    w_corridor_km = barrier.inputs.corridor_width_km
    y_picket_km = tl.y_picket_km
    y_entry_km = tl.y_entry_km
    y_horizon_end_km = tl.y_end_km
    x_track_km = tl.x_track_km
    t_start_s = tl.t_start_s
    t_end_s = tl.t_end_s

    warnings: list[ModelWarning] = []
    vehicles: list[AnimatedVehicle] = []
    loiter_tier_counts: list[int] = []
    loiter_total_assets = 0
    loiter_sizing_summary = "Delivered single-salvo effector"
    loiter_initial_spacing_km: float | None = None
    loiter_respaced_spacing_km: float | None = None

    origin_x_km = (
        -min(10.0, max(3.5, 0.35 * delivery_offset_km)) if delivery_offset_km > 0.0 else -3.5
    )
    origin_y_km = y_picket_km + delivery_offset_km
    launch_dist_km = math.hypot(tracking.handoff_x_km - origin_x_km, tracking.handoff_y_km - origin_y_km)
    max_envelope_km = r_launch_km + r_reach_km if mode == "delivered_effector" else r_loiter_km

    if mode == "delivered_effector":
        # [ASM-024, ASM-025] Delivered effector launched at t_handoff from configurable delivery origin
        v_weapon_km_s = (v_weapon_kt * KNOTS_TO_KMH) / 3600.0

        # AOU basket derating if AOU at handoff exceeds weapon reach basket [ASM-025]
        aou_basket_factor = 1.0
        if tracking.handoff_pass and tracking.r_aou_at_handoff_km > r_reach_km and r_reach_km > 0.0:
            aou_basket_factor = max(0.05, (r_reach_km / tracking.r_aou_at_handoff_km) ** 2)
            warnings.append(
                ModelWarning(
                    code="AOU_EXCEEDS_WEAPON_BASKET",
                    severity="warning",
                    assumption_id="ASM-025",
                    message=(
                        f"AOU at handoff ({tracking.r_aou_at_handoff_km:.1f} km) exceeds "
                        f"weapon reach basket R_reach ({r_reach_km:.1f} km). Effective P_eff "
                        f"derated by {aou_basket_factor:.2f}×."
                    ),
                )
            )

        p_eff_eff = max(0.02, min(0.99, p_eff_nom * aou_basket_factor))

        if not tracking.handoff_pass:
            engaged = False
            outcome_status = "NO_TRACKING_HANDOFF"
            outcome_summary = "No engagement: Stage 1b tracking handoff failed prior to weapon release."
            band = EngagementBand(
                active=False,
                y_start_km=tracking.handoff_y_km,
                y_end_km=tracking.handoff_y_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
            # Delivery origin stays READY
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_end_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )
        elif not active_feas.feasible:
            engaged = False
            outcome_status = "OUT_OF_ENVELOPE" if "envelope" in active_feas.reason.lower() else "INFEASIBLE_SPEED"
            outcome_summary = f"Engagement FAILED: {active_feas.reason}."
            warnings.append(
                ModelWarning(
                    code="EFFECTOR_INFEASIBLE",
                    severity="critical",
                    assumption_id="ASM-025",
                    message=outcome_summary,
                )
            )
            band = EngagementBand(
                active=False,
                y_start_km=tracking.handoff_y_km,
                y_end_km=tracking.handoff_y_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_end_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )
        else:
            # Geometrically valid deterministic engagement [ASM-022, ASM-023, ASM-024]
            t_launch_s = tracking.t_handoff_s
            t_weapon_arrive_s = _solve_2d_intercept_time_s(
                launch_x_km=origin_x_km,
                launch_y_km=origin_y_km,
                x_track_km=x_track_km,
                y_entry_km=y_entry_km,
                v_sub_km_s=v_sub_km_s,
                v_sprint_km_s=v_weapon_km_s,
                t_cue_s=t_launch_s,
            )
            t_neutralized_s = t_weapon_arrive_s + t_kill_s
            y_engage_start_km = tracking.handoff_y_km
            y_weapon_arr_km = y_entry_km + v_sub_km_s * t_weapon_arrive_s
            y_neutralized_km = y_entry_km + v_sub_km_s * t_neutralized_s
            band_depth_km = max(0.0, y_neutralized_km - y_engage_start_km)

            engaged = True
            outcome_status = "NEUTRALIZED"
            outcome_summary = (
                f"NEUTRALIZED at +{(t_neutralized_s / 60.0):.1f}m "
                f"(derived band {band_depth_km:.1f} km · E[shots]={1.0 / p_eff_eff:.2f})."
            )
            band = EngagementBand(
                active=True,
                y_start_km=y_engage_start_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=t_launch_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - t_launch_s,
            )

            # Delivery origin transitions READY -> RECOVERING (reload/re-orient) -> READY
            t_origin_ready = t_launch_s + t_recover_s
            vehicles.append(
                AnimatedVehicle(
                    id="DELIVERY-ORIGIN",
                    label="DELIVERY ORIGIN",
                    kind="delivery_origin",
                    color_slot=0,
                    r_bubble_km=r_launch_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_launch_s, x_km=origin_x_km, y_km=origin_y_km, state="RECOVERING", bubble_active=True),
                        Waypoint(t_s=t_origin_ready, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=max(t_end_s, t_origin_ready + 1.0), x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                    ],
                )
            )

            # Animated weapon vector: READY -> TRANSITING -> ENGAGING -> EXPENDED
            weapon_label = spec["short_name"].split()[0].upper()
            vehicles.append(
                AnimatedVehicle(
                    id=f"WPN-{weapon_label}",
                    label=weapon_label,
                    kind="weapon_effector",
                    color_slot=0,
                    r_bubble_km=r_reach_km,
                    waypoints=[
                        Waypoint(t_s=t_start_s, x_km=origin_x_km, y_km=origin_y_km, state="READY", bubble_active=False),
                        Waypoint(t_s=t_launch_s, x_km=origin_x_km, y_km=origin_y_km, state="TRANSITING", bubble_active=False),
                        Waypoint(t_s=t_weapon_arrive_s, x_km=x_track_km, y_km=y_weapon_arr_km, state="ENGAGED", bubble_active=True),
                        Waypoint(t_s=t_neutralized_s, x_km=x_track_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                        Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_track_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                    ],
                )
            )

        expected_shots = (1.0 / p_eff_eff) if p_eff_eff > 0.0 else None
        shots_90 = int(math.ceil(math.log(0.10) / math.log(1.0 - p_eff_eff))) if 0.0 < p_eff_eff < 1.0 else 1
        outcome = EffectorOutcome(
            engaged=engaged,
            status=outcome_status,
            summary=outcome_summary,
            stochastic_mode="deterministic",
            p_eff_nominal=p_eff_nom,
            p_eff_effective=p_eff_eff,
            aou_basket_factor=aou_basket_factor,
            expected_shots=expected_shots,
            shots_for_90pct=shots_90,
        )

    else:
        # [ASM-021, ASM-026] Dynamic Tapered Loitering Underwater Munitions Field (no static mines)
        y_field_top = y_picket_km + delivery_offset_km
        field_depth_km = max(10.0, y_horizon_end_km - y_field_top)
        dy_step = max(2.5, OVERLAP_SPACING_FACTOR * r_loiter_km)
        n_rows = max(1, min(8, int(math.ceil(field_depth_km / dy_step))))
        dy_cell = field_depth_km / n_rows

        v_loiter_km_s = (v_loiter_kt * KNOTS_TO_KMH) / 3600.0
        vis_half_w = max(barrier.d_km * 1.25, barrier.r_eff_km * 2.1, 28.0)

        tier_ys = [y_field_top + (r + 0.5) * dy_cell for r in range(n_rows)]
        # Pick the first loitering tier intersecting at or downstream of tracking handoff
        engage_tier = 0
        for idx, yr in enumerate(tier_ys):
            if yr + r_loiter_km >= tracking.handoff_y_km:
                engage_tier = idx
                break

        can_engage = tracking.handoff_pass and active_feas.feasible
        t_trigger_s = tracking.t_handoff_s
        t_neutralized_s = tracking.t_handoff_s
        y_engage_start_km = tracking.handoff_y_km
        y_neutralized_km = tracking.handoff_y_km

        for r in range(n_rows):
            y_r = tier_ys[r]
            delta_y_r = max(0.0, y_r - y_picket_km)
            # Trajectory-aware tapered capture half-width parallel to UUV field [ASM-018, ASM-026]
            r_capture_r = r_loiter_km + delta_y_r * (v_loiter_km_s / max(v_sub_km_s, 1e-9))
            s_lat_r = max(1.0, OVERLAP_SPACING_FACTOR * r_capture_r)
            n_cols_r = max(1, int(math.ceil(w_corridor_km / s_lat_r)))
            loiter_tier_counts.append(n_cols_r)

            s_init_r = w_corridor_km / n_cols_r
            s_respaced_r = compute_even_respace_spacing_km(w_corridor_km, n_cols_r)  # [ASM-021]

            max_shift_km = max(0.0, delta_y_r * (v_loiter_km_s / max(v_sub_km_s, 1e-9)) * 0.65)
            x_start_r = ((-1.0) ** (r + 1)) * min(0.42 * s_lat_r, max_shift_km)

            if r == engage_tier and can_engage:
                loiter_initial_spacing_km = s_init_r
                loiter_respaced_spacing_km = s_respaced_r

                y_sub_trigger = max(tracking.handoff_y_km, y_r - r_loiter_km)
                t_trigger_s = max(tracking.t_handoff_s, (y_sub_trigger - y_entry_km) / v_sub_km_s)
                t_neutralized_s = t_trigger_s + t_kill_s
                y_neutralized_km = y_entry_km + v_sub_km_s * t_neutralized_s

                glide_s = abs(x_start_r) / max(v_loiter_km_s, 1e-6)
                t_conv_start = max(tracking.t_handoff_s, t_trigger_s - glide_s)

                # Triggered single-use loitering munition: READY -> TRANSITING -> ENGAGED -> EXPENDED
                loit_wps = [
                    Waypoint(t_s=t_start_s, x_km=x_start_r, y_km=y_r, state="READY", bubble_active=False),
                    Waypoint(t_s=t_conv_start, x_km=x_start_r, y_km=y_r, state="TRANSITING", bubble_active=False),
                    Waypoint(t_s=t_trigger_s, x_km=x_track_km, y_km=y_sub_trigger, state="ENGAGED", bubble_active=True),
                    Waypoint(t_s=t_neutralized_s, x_km=x_track_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                    Waypoint(t_s=max(t_end_s, t_neutralized_s + 1.0), x_km=x_track_km, y_km=y_neutralized_km, state="EXPENDED", bubble_active=False),
                ]
                vehicles.append(
                    AnimatedVehicle(
                        id=f"LOIT-T{r + 1}",
                        label=f"LOIT-T{r + 1}",
                        kind="loitering_munition",
                        color_slot=0,
                        r_bubble_km=r_loiter_km,
                        waypoints=loit_wps,
                    )
                )

                # [ASM-021] Remaining active peer munitions in engaged tier evenly re-space over t_recover!
                s_local_respaced = s_lat_r * (s_respaced_r / max(s_init_r, 1e-6))
                k_side = 1
                while k_side <= 3:
                    x0_pos = x_start_r + k_side * s_lat_r
                    x0_neg = x_start_r - k_side * s_lat_r
                    x1_pos = x_start_r + (k_side - 0.5) * s_local_respaced
                    x1_neg = x_start_r - (k_side - 0.5) * s_local_respaced
                    added_any = False
                    for side_tag, x0_p, x1_p in (("R", x0_pos, x1_pos), ("L", x0_neg, x1_neg)):
                        if abs(x0_p) <= vis_half_w:
                            shift_s = abs(x1_p - x0_p) / max(v_loiter_km_s, 1e-6)
                            t_respace_end = t_neutralized_s + max(t_recover_s, shift_s)
                            vehicles.append(
                                AnimatedVehicle(
                                    id=f"LOIT-T{r + 1}{side_tag}{k_side}",
                                    label=f"L-T{r + 1}{side_tag}{k_side}",
                                    kind="loitering_peer",
                                    color_slot=0,
                                    r_bubble_km=r_loiter_km,
                                    waypoints=[
                                        Waypoint(t_s=t_start_s, x_km=x0_p, y_km=y_r, state="READY", bubble_active=False),
                                        Waypoint(t_s=t_neutralized_s, x_km=x0_p, y_km=y_r, state="RECOVERING", bubble_active=False),
                                        Waypoint(t_s=t_respace_end, x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                                        Waypoint(t_s=max(t_end_s, t_respace_end + 1.0), x_km=x1_p, y_km=y_r, state="READY", bubble_active=False),
                                    ],
                                )
                            )
                            added_any = True
                    if not added_any:
                        break
                    k_side += 1
            else:
                # Non-engaged tiers stay READY across the tapered loitering field
                for k_off in range(-3, 4):
                    xp = x_start_r + k_off * s_lat_r
                    if abs(xp) <= vis_half_w:
                        vehicles.append(
                            AnimatedVehicle(
                                id=f"LOIT-T{r + 1}P{k_off + 3}",
                                label=f"L-T{r + 1}",
                                kind="loitering_peer",
                                color_slot=1,
                                r_bubble_km=r_loiter_km,
                                waypoints=[
                                    Waypoint(t_s=t_start_s, x_km=xp, y_km=y_r, state="READY", bubble_active=False),
                                    Waypoint(t_s=t_end_s, x_km=xp, y_km=y_r, state="READY", bubble_active=False),
                                ],
                            )
                        )

        loiter_total_assets = sum(loiter_tier_counts)
        taper_str = " → ".join(str(c) for c in loiter_tier_counts[:5])
        if len(loiter_tier_counts) > 5:
            taper_str += " → …"
        loiter_sizing_summary = f"{loiter_total_assets} loitering units ({taper_str} / tier)"

        if not tracking.handoff_pass:
            engaged = False
            outcome_status = "NO_TRACKING_HANDOFF"
            outcome_summary = "No engagement: Stage 1b tracking handoff failed prior to loitering cue."
            band = EngagementBand(
                active=False,
                y_start_km=y_engage_start_km,
                y_end_km=y_engage_start_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
        elif not active_feas.feasible:
            engaged = False
            outcome_status = "INFEASIBLE_SPEED"
            outcome_summary = f"Engagement FAILED: {active_feas.reason}."
            warnings.append(
                ModelWarning(
                    code="EFFECTOR_INFEASIBLE",
                    severity="critical",
                    assumption_id="ASM-026",
                    message=outcome_summary,
                )
            )
            band = EngagementBand(
                active=False,
                y_start_km=y_engage_start_km,
                y_end_km=y_engage_start_km,
                band_depth_km=0.0,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=tracking.t_handoff_s,
                total_engage_duration_s=0.0,
            )
        else:
            engaged = True
            outcome_status = "NEUTRALIZED"
            band_depth_km = max(0.0, y_neutralized_km - y_engage_start_km)
            outcome_summary = (
                f"NEUTRALIZED by LOIT-T{engage_tier + 1} at +{(t_neutralized_s / 60.0):.1f}m "
                f"(derived band {band_depth_km:.1f} km · peers re-space evenly)."
            )
            band = EngagementBand(
                active=True,
                y_start_km=y_engage_start_km,
                y_end_km=y_neutralized_km,
                band_depth_km=band_depth_km,
                t_start_s=tracking.t_handoff_s,
                t_neutralized_s=t_neutralized_s,
                total_engage_duration_s=t_neutralized_s - tracking.t_handoff_s,
            )

        expected_shots = 1.0 / p_eff_nom
        shots_90 = int(math.ceil(math.log(0.10) / math.log(1.0 - p_eff_nom))) if p_eff_nom < 1.0 else 1
        outcome = EffectorOutcome(
            engaged=engaged,
            status=outcome_status,
            summary=outcome_summary,
            stochastic_mode="deterministic",
            p_eff_nominal=p_eff_nom,
            p_eff_effective=p_eff_nom,
            aou_basket_factor=1.0,
            expected_shots=expected_shots,
            shots_for_90pct=shots_90,
        )

    return EffectorResult(
        effector_id=eff_id,
        effector_name=spec["name"],
        mode=mode,
        platform_group_id=spec["platform_group_id"],
        assumption_id=spec["assumption_id"],
        delivery_offset_km=delivery_offset_km,
        r_launch_km=r_launch_km,
        r_reach_km=r_reach_km,
        v_weapon_knots=v_weapon_kt,
        t_kill_s=t_kill_s,
        t_recover_s=t_recover_s,
        r_loiter_km=r_loiter_km,
        v_loiter_knots=v_loiter_kt,
        feasible=active_feas.feasible,
        feasibility_reason=active_feas.reason,
        effector_feasibility=all_feas,
        engagement_band=band,
        outcome=outcome,
        origin_x_km=origin_x_km,
        origin_y_km=origin_y_km,
        launch_distance_km=launch_dist_km,
        max_envelope_km=max_envelope_km,
        loiter_tier_counts=loiter_tier_counts,
        loiter_total_assets=loiter_total_assets,
        loiter_sizing_summary=loiter_sizing_summary,
        loiter_initial_spacing_km=loiter_initial_spacing_km,
        loiter_respaced_spacing_km=loiter_respaced_spacing_km,
        vehicles=vehicles,
        warnings=warnings,
    )
