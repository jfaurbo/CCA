"""Centralized open-source baselines, derating bounds, and model constants.

Every hardcoded constant or heuristic is explicitly tagged with its matching
ID from ASSUMPTIONS.md (ASM-xxx / SIMP-xxx) for end-to-end traceability.
Cost models are deferred to Stage 2+ [ASM-007, ASM-016].
"""

from __future__ import annotations

from typing import Any

from backend.parameters import ParamRange

# Exact international nautical mile conversion (1 knot = 1.852 km/h)
KNOTS_TO_KMH: float = 1.852

# [ASM-002] Yasen-M (Project 885M SSGN) open-source threat reference baseline
YASEN_M_BASELINE: dict[str, Any] = {
    "id": "yasen_m_885m",
    "name": "Yasen-M (Project 885M SSGN)",
    "assumption_id": "ASM-002",
    "simplification_id": "SIMP-001",
    "quiet_speed_range_knots": [8.0, 10.0],  # [ASM-002]
    "sprint_speed_range_knots": [24.0, 31.0],  # [ASM-002, ASM-009]
    "hull_length_m": 130.0,  # [ASM-002]
    "hull_beam_m": 13.0,  # [ASM-002]
    "source_note": (
        "Open-source naval estimates (USNI, CRS, Jane's). Quiet mode fixes transit at "
        "quietest tactical speed [SIMP-001]; Sprint/Dash mode increases v_sub and applies "
        "passive acoustic multiplier [ASM-009]."
    ),
}

# [ASM-003] Passive array-length-driven nominal detection range power-law constants
# R_nom = R_base * (L / L_base) ** alpha
DEFAULT_R_BASE_KM = ParamRange(
    key="r_base_km",
    label="Reference Nominal Range (R_base)",
    value=18.0,  # [ASM-003]
    min_val=5.0,
    max_val=50.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-003",
    description="Nominal passive detection range at reference aperture length L_base.",
)

DEFAULT_L_BASE_M = ParamRange(
    key="l_base_m",
    label="Reference Array Length (L_base)",
    value=200.0,  # [ASM-003]
    min_val=50.0,
    max_val=500.0,
    step=10.0,
    unit="m",
    assumption_id="ASM-003",
    description="Reference passive linear array aperture length for R_base.",
)

DEFAULT_ALPHA = ParamRange(
    key="alpha",
    label="Aperture Scaling Exponent (α)",
    value=0.45,  # [ASM-003]
    min_val=0.30,
    max_val=0.55,
    step=0.01,
    unit="",
    assumption_id="ASM-003",
    description="Power-law exponent linking passive array length L to nominal detection range.",
)

# [ASM-004] Cookie-cutter binary step detection threshold
COOKIE_CUTTER_PD_INSIDE: float = 1.0  # [ASM-004]
COOKIE_CUTTER_PD_OUTSIDE: float = 0.0  # [ASM-004]

# [ASM-005] Confidence derating factor (R_eff = eta * R_nom)
DEFAULT_ETA = ParamRange(
    key="eta",
    label="Confidence Derating (η)",
    value=0.75,  # [ASM-005]
    min_val=0.50,
    max_val=1.00,
    step=0.01,
    unit="",
    assumption_id="ASM-005",
    description="Reduced-order derating multiplier converting R_nom into R_eff.",
)

# [ASM-006, ASM-017] Canonical 2-sensor picket spacing & constraint ratios
MIN_SPACING_TO_REFF_RATIO: float = 0.5  # [ASM-006] Floor: d >= 0.5 * R_eff
GAP_SPACING_TO_REFF_RATIO: float = 2.0  # [ASM-006] Coverage gap warning: d >= 2.0 * R_eff

DEFAULT_PICKET_SPACING_KM = ParamRange(
    key="picket_spacing_km",
    label="Picket Sensor Spacing (d)",
    value=20.0,  # [ASM-017] Spacing between the two canonical picket sensors P-01 and P-02
    min_val=5.0,
    max_val=80.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-017",
    description="Lateral spacing between the two canonical picket sensors defining the saddle geometry.",
)

DEFAULT_ARRAY_LENGTH_M = ParamRange(
    key="array_length_m",
    label="Array Length (L)",
    value=200.0,  # [ASM-003]
    min_val=50.0,
    max_val=1000.0,
    step=10.0,
    unit="m",
    assumption_id="ASM-003",
    description="Passive hydrophone array aperture length per homogeneous picket node.",
)

# [SIMP-001] Submarine quiet tactical transit speed
DEFAULT_V_QUIET_KNOTS = ParamRange(
    key="v_quiet_knots",
    label="Quiet Transit Speed (v_quiet)",
    value=9.0,  # [SIMP-001]
    min_val=4.0,
    max_val=20.0,
    step=0.5,
    unit="kt",
    assumption_id="SIMP-001",
    description="Fixed quiet tactical transit speed used as worst-case passive detection baseline.",
)

# [ASM-009] Submarine Sprint/Dash speed & acoustic bubble multiplier
DEFAULT_V_SPRINT_SUB_KNOTS = ParamRange(
    key="v_sprint_sub_knots",
    label="Sprint / Dash Speed (v_sub)",
    value=25.0,  # [ASM-009]
    min_val=18.0,
    max_val=31.0,
    step=0.5,
    unit="kt",
    assumption_id="ASM-009",
    description="Yasen-M high-speed dash velocity when Sub Speed Toggle is set to Sprint/Dash.",
)

DEFAULT_K_ACOUSTIC_SPRINT = ParamRange(
    key="k_acoustic_sprint",
    label="Sprint Passive Acoustic Factor",
    value=1.65,  # [ASM-009]
    min_val=1.25,
    max_val=2.20,
    step=0.05,
    unit="×",
    assumption_id="ASM-009",
    description="Passive range/bubble expansion factor applied during Sprint/Dash mode.",
)

ACTIVE_SONAR_SPRINT_FACTOR: float = 1.0  # [ASM-009]

# Shared Setup tab parameters (common across all capabilities)
DEFAULT_CORRIDOR_WIDTH_KM = ParamRange(
    key="corridor_width_km",
    label="Total Corridor Width (W)",
    value=120.0,  # [ASM-017] Used to calculate total required barrier & behind-picket counts
    min_val=30.0,
    max_val=500.0,
    step=10.0,
    unit="km",
    assumption_id="ASM-017",
    description="Total geographic choke/corridor width used to compute required asset counts.",
)

DEFAULT_TRANSIT_DEPTH_KM = ParamRange(
    key="transit_depth_km",
    label="Simulation Horizon Depth (D)",
    value=95.0,  # [ASM-019] Visual transit depth (prosecution depth deferred to engagement stage)
    min_val=40.0,
    max_val=250.0,
    step=5.0,
    unit="km",
    assumption_id="ASM-019",
    description="North-south water box depth for visualizing transit and behind-picket handoffs.",
)

DEFAULT_R0_AOU_KM = ParamRange(
    key="r0_aou_km",
    label="Initial Cue Uncertainty (r_0)",
    value=2.5,  # [ASM-011]
    min_val=0.5,
    max_val=10.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-011",
    description="Initial AOU radius at leading-edge detection t=0 before tracker handoff.",
)

DEFAULT_T_CUE_MIN = ParamRange(
    key="t_cue_min",
    label="C2 Cue Latency (t_cue)",
    value=2.0,  # [ASM-012]
    min_val=0.0,
    max_val=15.0,
    step=0.5,
    unit="min",
    assumption_id="ASM-012",
    description="Classification & command relay delay after t=0 prior to tracker launch.",
)

# Stage 1b physical timing constants
C2_CUE_LATENCY_S: float = 120.0  # [ASM-012] Default 2.0 min
HANDOFF_TARGET_MARGIN_S: float = 180.0  # [ASM-012] Target pickup 3 min before t_exp exit
HELO_DIP_CYCLE_S: float = 360.0  # [ASM-013] 6.0 min hover/dip/ping/reel cycle
HELO_PAIR_SIZE: int = 2  # [ASM-013] 2-helo alternating leapfrog pair (HELO-A & HELO-B)
UUV_COMM_SURFACE_S: float = 600.0  # [ASM-014] 10.0 min ascent + RF/satcom + descent
UUV_MIN_LEG_DWELL_S: float = 240.0  # [ASM-010, ASM-014] 4.0 min min acoustic leg dwell
STATIC_SENSOR_MIN_DWELL_S: float = 120.0  # [ASM-010] 2.0 min min dwell for sonobuoy/rocket
OVERLAP_SPACING_FACTOR: float = 1.5  # [ASM-013, ASM-014, ASM-018] 25% diameter overlap

# [ASM-013, ASM-014, ASM-015, ASM-018, ASM-020] Stage 1b Tracking Capability Archetypes
# Note: Behind-picket counts are calculated outputs [ASM-017], NOT manual inputs.
TRACKER_ARCHETYPES: dict[str, dict[str, Any]] = {
    "aircraft_sonobuoy": {
        "id": "aircraft_sonobuoy",
        "name": "Fast Aircraft + Sonobuoys",
        "short_name": "Fast Aircraft + Sonobuoys",
        "mode": "air_sonobuoy",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "stage2_note": "MPA ladder-track sonobuoy seeding range overhead deferred to Stage 2+ [ASM-020].",
        "summary": "High-speed MPA dashing from standoff orbit to seed passive sonobuoys ahead of AOU growth (ladder-track range overhead noted in ASM-020).",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Aircraft Sprint Speed (v_sprint)",
                value=320.0,  # [ASM-013]
                min_val=180.0,
                max_val=500.0,
                step=10.0,
                unit="kt",
                assumption_id="ASM-013",
                description="MPA dash speed from standoff standby orbit to cue datum.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Sonobuoy Bubble (R_track)",
                value=5.0,  # [ASM-013]
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive acoustic radius per deployed sonobuoy.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Orbit Offset",
                value=120.0,  # [ASM-013]
                min_val=20.0,
                max_val=350.0,
                step=10.0,
                unit="km",
                assumption_id="ASM-013",
                description="Standoff distance behind picket prior to cue dispatch.",
            ),
        },
    },
    "helicopter_dipping": {
        "id": "helicopter_dipping",
        "name": "Helicopters (Dipping Sonar)",
        "short_name": "Helicopters (Dipping Sonar)",
        "mode": "helo_dipping",
        "sensor_type": "active",
        "speculative": False,
        "assumption_id": "ASM-013",
        "summary": "Alternating 2-helo leapfrog pair (HELO-A / HELO-B): active dipper holds track while partner leapfrogs ahead (max 1–2 rings ever active).",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Helo Dash Speed (v_sprint)",
                value=135.0,  # [ASM-013]
                min_val=80.0,
                max_val=220.0,
                step=5.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Helicopter transit and leapfrog reposition speed.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Active Dip Bubble (R_track)",
                value=6.0,  # [ASM-013]
                min_val=2.0,
                max_val=18.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Active dipping sonar detection radius (speed-invariant [ASM-009]).",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=22.0,  # [ASM-013]
                min_val=10.0,
                max_val=80.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset for helicopter pair.",
            ),
        },
    },
    "usv": {
        "id": "usv",
        "name": "USV (Uncrewed Surface)",
        "short_name": "USV (Uncrewed Surface)",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "summary": "Uncrewed surface trackers spaced behind picket to intercept just before passive exit and pace the target continuously.",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="USV Sprint Speed (v_sprint)",
                value=28.0,  # [ASM-013]
                min_val=12.0,
                max_val=50.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum transit/intercept speed from behind-picket standby station.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="USV Tracking Speed (v_track)",
                value=14.0,  # [ASM-013]
                min_val=6.0,
                max_val=35.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum quiet acoustic pacing/tracking speed while holding contact.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="USV Sonar Bubble (R_track)",
                value=8.0,  # [ASM-013]
                min_val=2.0,
                max_val=25.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive sonar tracking bubble radius.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=18.0,  # [ASM-013]
                min_val=8.0,
                max_val=50.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset (honest launch behind passive zone).",
            ),
        },
    },
    "uuv_relay_field": {
        "id": "uuv_relay_field",
        "name": "UUV (Tapered Relay Field / Comm-Surface)",
        "short_name": "UUV (Relay Field / Comm-Surface)",
        "mode": "uuv_relay_field",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-018",
        "summary": "Trajectory-aware tapered UUV field behind picket: deeper tiers require fewer UUVs as lead time lets them intercept the sub's line, then pop up for comms.",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="UUV Local Maneuver Speed (v_uuv)",
                value=4.0,  # [ASM-018] Used for lateral trajectory intercept, NOT overtaking
                min_val=1.0,
                max_val=10.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-018",
                description="Lateral intercept speed allowing deeper relay tiers to taper count without overtaking.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="UUV Relay Bubble (R_track)",
                value=5.0,  # [ASM-014]
                min_val=1.5,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-014",
                description="Nominal passive bubble driving front-tier density and minimum leg dwell.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Field Setback Offset",
                value=4.0,  # [ASM-014]
                min_val=0.0,
                max_val=25.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-014",
                description="Setback between picket axis and leading edge of tapered UUV relay field.",
            ),
        },
    },
    "crewed_surface_ssk": {
        "id": "crewed_surface_ssk",
        "name": "Crewed Surface / SSK",
        "short_name": "Crewed Surface / SSK",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "summary": "Crewed ASW frigate or diesel-electric SSK with larger passive sonar bubble but constrained quiet tracking speed.",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Hull Sprint Speed (v_sprint)",
                value=22.0,  # [ASM-013]
                min_val=14.0,
                max_val=34.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum tactical intercept speed (SSK/frigate band).",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Quiet Tracking Speed (v_track)",
                value=12.0,  # [ASM-013]
                min_val=6.0,
                max_val=28.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum quiet acoustic pacing speed before self-noise degrades sonar.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Hull/Towed Bubble (R_track)",
                value=12.0,  # [ASM-013]
                min_val=4.0,
                max_val=30.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive sonar tracking bubble radius.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=20.0,  # [ASM-013]
                min_val=8.0,
                max_val=50.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset.",
            ),
        },
    },
    "rocket_sensor": {
        "id": "rocket_sensor",
        "name": "Rocket-Delivered Sensor (Experimental)",
        "short_name": "Rocket-Delivered Sensor*",
        "mode": "rocket_sensor",
        "sensor_type": "passive",
        "speculative": True,  # [ASM-015]
        "assumption_id": "ASM-015",
        "summary": "Speculative boost-glide rocket inserting static acoustic sensors rapidly ahead of AOU growth [ASM-015].",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Rocket Insertion Speed (v_sprint)",
                value=1200.0,  # [ASM-015]
                min_val=400.0,
                max_val=2500.0,
                step=50.0,
                unit="kt",
                assumption_id="ASM-015",
                description="Average supersonic rocket/boost-glide payload delivery speed.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Water Tracking Speed (v_track)",
                value=0.0,  # [ASM-015]
                min_val=0.0,
                max_val=4.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-015",
                description="In-water mobility after splashdown (zero/static baseline).",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="Splashed Sensor Bubble (R_track)",
                value=6.0,  # [ASM-015]
                min_val=2.0,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-015",
                description="Nominal passive acoustic radius of rocket-delivered sensor payload.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standoff Launch Range",
                value=150.0,  # [ASM-015]
                min_val=30.0,
                max_val=400.0,
                step=10.0,
                unit="km",
                assumption_id="ASM-015",
                description="Standoff distance from launcher behind picket to cue datum.",
            ),
        },
    },
}

DEFAULT_TRACKER_ARCHETYPE_ID: str = "usv"


def get_parameter_schema() -> dict[str, Any]:
    """Return structured parameter metadata and baseline constants for frontend sync."""
    sliders = [
        DEFAULT_CORRIDOR_WIDTH_KM,
        DEFAULT_TRANSIT_DEPTH_KM,
        DEFAULT_PICKET_SPACING_KM,
        DEFAULT_ARRAY_LENGTH_M,
        DEFAULT_ETA,
        DEFAULT_V_QUIET_KNOTS,
        DEFAULT_V_SPRINT_SUB_KNOTS,
        DEFAULT_K_ACOUSTIC_SPRINT,
        DEFAULT_R0_AOU_KM,
        DEFAULT_T_CUE_MIN,
    ]
    physics_constants = [
        DEFAULT_R_BASE_KM,
        DEFAULT_L_BASE_M,
        DEFAULT_ALPHA,
    ]
    archetypes_serialized: dict[str, Any] = {}
    for arch_id, arch in TRACKER_ARCHETYPES.items():
        archetypes_serialized[arch_id] = {
            **{k: v for k, v in arch.items() if k != "params"},
            "params": {pk: pv.to_dict() for pk, pv in arch["params"].items()},
        }

    return {
        "threat": YASEN_M_BASELINE,
        "sliders": {p.key: p.to_dict() for p in sliders},
        "physics_constants": {p.key: p.to_dict() for p in physics_constants},
        "default_archetype": DEFAULT_TRACKER_ARCHETYPE_ID,
        "archetypes": archetypes_serialized,
        "constraints": {
            "min_spacing_to_reff_ratio": MIN_SPACING_TO_REFF_RATIO,  # [ASM-006]
            "gap_spacing_to_reff_ratio": GAP_SPACING_TO_REFF_RATIO,  # [ASM-006]
            "cookie_cutter_pd_inside": COOKIE_CUTTER_PD_INSIDE,  # [ASM-004]
            "cookie_cutter_pd_outside": COOKIE_CUTTER_PD_OUTSIDE,  # [ASM-004]
            "knots_to_kmh": KNOTS_TO_KMH,
            "c2_cue_latency_s": C2_CUE_LATENCY_S,  # [ASM-012]
            "helo_dip_cycle_s": HELO_DIP_CYCLE_S,  # [ASM-013]
            "helo_pair_size": HELO_PAIR_SIZE,  # [ASM-013]
            "uuv_comm_surface_s": UUV_COMM_SURFACE_S,  # [ASM-014]
            "uuv_min_leg_dwell_s": UUV_MIN_LEG_DWELL_S,  # [ASM-014]
            "active_sonar_sprint_factor": ACTIVE_SONAR_SPRINT_FACTOR,  # [ASM-009]
        },
    }
