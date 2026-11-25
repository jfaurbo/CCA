"""Centralized open-source baselines, derating bounds, and model constants.

Every hardcoded constant or heuristic is explicitly tagged with its matching
ID from ASSUMPTIONS.md (ASM-xxx / SIMP-xxx) for end-to-end traceability.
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
    "hull_length_m": 130.0,  # [ASM-002] Open-source approximate overall length
    "hull_beam_m": 13.0,  # [ASM-002] Open-source approximate beam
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
    value=18.0,  # [ASM-003] ~9.7 nmi against quiet modern SSGN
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
    value=200.0,  # [ASM-003] Reference acoustic aperture length (m)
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
    value=0.45,  # [ASM-003] Practical ocean spreading + coherence roll-off (0.30-0.55)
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

# [ASM-006] Barrier geometry & spacing constraint ratios
MIN_SPACING_TO_REFF_RATIO: float = 0.5  # [ASM-006] Floor: d >= 0.5 * R_eff
GAP_SPACING_TO_REFF_RATIO: float = 2.0  # [ASM-006] Coverage gap warning: d >= 2.0 * R_eff

# [SIMP-001] Submarine quiet tactical transit speed
DEFAULT_V_QUIET_KNOTS = ParamRange(
    key="v_quiet_knots",
    label="Quiet Transit Speed (v_quiet)",
    value=9.0,  # [SIMP-001] Center of ~8-10 kt open-source Yasen-M quiet transit band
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
    label="Sub Sprint/Dash Speed (v_sprint_sub)",
    value=25.0,  # [ASM-009] High-speed submerged sprint/dash baseline (18-31 kt)
    min_val=18.0,
    max_val=31.0,
    step=0.5,
    unit="kt",
    assumption_id="ASM-009",
    description="Yasen-M high-speed dash velocity when Sub Speed Toggle is set to Sprint/Dash.",
)

DEFAULT_K_ACOUSTIC_SPRINT = ParamRange(
    key="k_acoustic_sprint",
    label="Sprint Passive Acoustic Multiplier",
    value=1.65,  # [ASM-009] ~+10-15 dB SL increase under practical spreading
    min_val=1.25,
    max_val=2.20,
    step=0.05,
    unit="×",
    assumption_id="ASM-009",
    description="Passive range/bubble expansion factor applied during Sprint/Dash mode.",
)

ACTIVE_SONAR_SPRINT_FACTOR: float = 1.0  # [ASM-009] Active target strength speed-invariant

# Corridor and barrier parametric slider specifications
DEFAULT_CORRIDOR_WIDTH_KM = ParamRange(
    key="corridor_width_km",
    label="Corridor Width (W)",
    value=120.0,  # [ASM-006]
    min_val=20.0,
    max_val=500.0,
    step=5.0,
    unit="km",
    assumption_id="ASM-006",
    description="Width of the 2D planar water corridor spanned by the passive picket.",
)

DEFAULT_TRANSIT_DEPTH_KM = ParamRange(
    key="transit_depth_km",
    label="Transit Depth (D)",
    value=80.0,  # [ASM-006]
    min_val=20.0,
    max_val=300.0,
    step=5.0,
    unit="km",
    assumption_id="ASM-006",
    description="North-south depth of the 2D water bounding box across the barrier.",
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
    description="Passive hydrophone array aperture length per homogeneous barrier node.",
)

DEFAULT_NODE_COUNT = ParamRange(
    key="node_count",
    label="Number of Nodes (N)",
    value=6.0,  # [ASM-006]
    min_val=1.0,
    max_val=40.0,
    step=1.0,
    unit="nodes",
    assumption_id="ASM-006",
    description="Number of homogeneous passive sensor nodes along the horizontal picket.",
)

# [ASM-007] Parametric node cost heuristic: Cost_node(L) = C_fixed + C_per_meter * L
DEFAULT_C_FIXED_USD = ParamRange(
    key="c_fixed_usd",
    label="Fixed Node Cost (C_fixed)",
    value=1_500_000.0,  # [ASM-007] $1.50M placeholder fixed node hardware/comms/power
    min_val=100_000.0,
    max_val=10_000_000.0,
    step=100_000.0,
    unit="USD",
    assumption_id="ASM-007",
    description="Fixed unit cost per passive node (hull, power, mooring, comms gateway).",
)

DEFAULT_C_PER_METER_USD = ParamRange(
    key="c_per_meter_usd",
    label="Array Cost / Meter (C_per_meter)",
    value=3_000.0,  # [ASM-007] $3,000/m placeholder passive array aperture cost
    min_val=500.0,
    max_val=20_000.0,
    step=250.0,
    unit="USD/m",
    assumption_id="ASM-007",
    description="Marginal wet-end passive array hardware cost per meter of aperture.",
)

# ==============================================================================
# Stage 1b: Behind-Picket Prosecution, AOU Growth, and Tracking Archetypes
# ==============================================================================

DEFAULT_D_PROSECUTE_KM = ParamRange(
    key="d_prosecute_km",
    label="Prosecution Depth (D_prosecute)",
    value=35.0,  # [ASM-013, ASM-014] Downstream tracking zone depth behind picket
    min_val=10.0,
    max_val=180.0,
    step=5.0,
    unit="km",
    assumption_id="ASM-013",
    description="Downstream depth behind the passive picket over which tracking/relay is maintained.",
)

DEFAULT_R0_AOU_KM = ParamRange(
    key="r0_aou_km",
    label="Initial Cue Uncertainty (r_0)",
    value=2.5,  # [ASM-011] Initial passive cross-fix / localization uncertainty at t=0
    min_val=0.5,
    max_val=10.0,
    step=0.5,
    unit="km",
    assumption_id="ASM-011",
    description="Initial AOU radius at leading-edge detection t=0 before tracker handoff.",
)

C2_CUE_LATENCY_S: float = 120.0  # [ASM-012] 2.0 min passive classification & tasking delay
HELO_DIP_CYCLE_S: float = 360.0  # [ASM-013] 6.0 min hover/dip/ping/reel cycle
UUV_COMM_SURFACE_S: float = 600.0  # [ASM-014] 10.0 min ascent + burst RF/satcom + descent
UUV_MIN_LEG_DWELL_S: float = 240.0  # [ASM-010, ASM-014] 4.0 min min acoustic leg dwell
STATIC_SENSOR_MIN_DWELL_S: float = 120.0  # [ASM-010] 2.0 min min dwell for sonobuoy/rocket
OVERLAP_SPACING_FACTOR: float = 1.5  # [ASM-013, ASM-014] 25% diameter overlap between adjacent bubbles

# [ASM-013, ASM-014, ASM-015, ASM-016] Stage 1b Tracking Capability Archetypes
TRACKER_ARCHETYPES: dict[str, dict[str, Any]] = {
    "aircraft_sonobuoy": {
        "id": "aircraft_sonobuoy",
        "name": "Fast Aircraft + Sonobuoys",
        "short_name": "MPA + Buoys",
        "mode": "air_sonobuoy",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "cost_assumption_id": "ASM-016",
        "summary": "High-speed maritime patrol aircraft seeding passive sonobuoy fields across AOU and prosecution leg.",
        "unit_cost_usd": 80_000.0,  # [ASM-016] Placeholder per-sortie operating allocation
        "expendable_unit_cost_usd": 2_500.0,  # [ASM-016] Placeholder per sonobuoy
        "cost_unit_label": "sortie + buoys",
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
                description="MPA dash speed from behind-picket standby orbit to cue datum.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Buoy Drift / Water Speed (v_track)",
                value=0.0,  # [ASM-013] Static/drifting dropped sonobuoys
                min_val=0.0,
                max_val=4.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-013",
                description="In-water tracking speed of deployed sonobuoys (static/drifting).",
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
            "n_station": ParamRange(
                key="n_station",
                label="On-Call MPA Stations (n_station)",
                value=1.0,  # [ASM-013]
                min_val=1.0,
                max_val=4.0,
                step=1.0,
                unit="aircraft",
                assumption_id="ASM-013",
                description="Number of standby aircraft orbits covering corridor width W.",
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
                description="Standby distance behind picket prior to cue dispatch.",
            ),
        },
    },
    "helicopter_dipping": {
        "id": "helicopter_dipping",
        "name": "Helicopters (Dipping Sonar)",
        "short_name": "Helos (Dip)",
        "mode": "helo_dipping",
        "sensor_type": "active",
        "speculative": False,
        "assumption_id": "ASM-013",
        "cost_assumption_id": "ASM-016",
        "summary": "Moderate-speed ASW helicopters executing multi-asset dipping sonar leapfrog handoffs behind the picket.",
        "unit_cost_usd": 1_800_000.0,  # [ASM-016] Placeholder per stationed helo allocation
        "expendable_unit_cost_usd": 0.0,
        "cost_unit_label": "per station",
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
                description="Helicopter transit/leapfrog speed between dipping stations.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="Dipping Hover Speed (v_track)",
                value=0.0,  # [ASM-013] Stationary while transducer is dipped
                min_val=0.0,
                max_val=5.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-013",
                description="Water speed during active dipping sonar hover.",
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
            "n_station": ParamRange(
                key="n_station",
                label="Stationed Helos (n_station)",
                value=2.0,  # [ASM-013]
                min_val=1.0,
                max_val=8.0,
                step=1.0,
                unit="helos",
                assumption_id="ASM-013",
                description="Multi-asset helicopter station count distributed behind picket.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=15.0,  # [ASM-013]
                min_val=5.0,
                max_val=80.0,
                step=5.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset for helicopter stations.",
            ),
        },
    },
    "usv": {
        "id": "usv",
        "name": "USV (Uncrewed Surface)",
        "short_name": "USV",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "cost_assumption_id": "ASM-016",
        "summary": "Uncrewed surface trackers sprinting to intercept cue datum and pacing target with towed/hull sonar.",
        "unit_cost_usd": 6_000_000.0,  # [ASM-016] Placeholder per ASW USV unit
        "expendable_unit_cost_usd": 0.0,
        "cost_unit_label": "per USV",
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
                description="Maximum transit/intercept speed from behind-picket station.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="USV Tracking Speed (v_track)",
                value=14.0,  # [ASM-013] Quiet towed-array pacing speed
                min_val=6.0,
                max_val=35.0,
                step=1.0,
                unit="kt",
                assumption_id="ASM-013",
                description="Maximum acoustic pacing/tracking speed while maintaining contact.",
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
            "n_station": ParamRange(
                key="n_station",
                label="USV Picket Stations (n_station)",
                value=3.0,  # [ASM-013]
                min_val=1.0,
                max_val=12.0,
                step=1.0,
                unit="USVs",
                assumption_id="ASM-013",
                description="Number of USVs auto-distributed across corridor width W.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=10.0,  # [ASM-013]
                min_val=2.0,
                max_val=50.0,
                step=2.0,
                unit="km",
                assumption_id="ASM-013",
                description="Behind-picket standby patrol offset for USV line.",
            ),
        },
    },
    "uuv_relay_field": {
        "id": "uuv_relay_field",
        "name": "UUV (Relay Field / Comm-Surface)",
        "short_name": "UUV Relay Field",
        "mode": "uuv_relay_field",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-014",
        "cost_assumption_id": "ASM-016",
        "summary": "Calculated-density UUV field behind picket executing sequential relay handoffs and surfacing for comms after each leg.",
        "unit_cost_usd": 1_200_000.0,  # [ASM-016] Placeholder per autonomous UUV relay node
        "expendable_unit_cost_usd": 0.0,
        "cost_unit_label": "per UUV node",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="UUV Station-Keep Speed",
                value=4.0,  # [ASM-014] No slow-UUV overtake assumption
                min_val=2.0,
                max_val=10.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-014",
                description="Station-keeping speed only; relay handoffs rely on field density, not overtake.",
            ),
            "v_track_knots": ParamRange(
                key="v_track_knots",
                label="UUV Loiter Speed (v_track)",
                value=3.0,  # [ASM-014]
                min_val=1.0,
                max_val=8.0,
                step=0.5,
                unit="kt",
                assumption_id="ASM-014",
                description="Quiet underwater loiter speed inside relay cell.",
            ),
            "r_track_km": ParamRange(
                key="r_track_km",
                label="UUV Relay Bubble (R_track)",
                value=5.0,  # [ASM-014]
                min_val=1.0,
                max_val=15.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-014",
                description="Nominal passive bubble driving automated UUV field spacing & density.",
            ),
            "n_station": ParamRange(
                key="n_station",
                label="Redundancy Multiplier",
                value=1.0,  # [ASM-014] 1x = minimum contiguous overlap field
                min_val=1.0,
                max_val=2.0,
                step=1.0,
                unit="×",
                assumption_id="ASM-014",
                description="Field redundancy factor applied to calculated contiguous relay density.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Field Setback Offset",
                value=0.0,  # [ASM-014] Starts immediately behind picket line
                min_val=0.0,
                max_val=25.0,
                step=1.0,
                unit="km",
                assumption_id="ASM-014",
                description="Gap between passive picket axis and leading edge of UUV relay field.",
            ),
        },
    },
    "crewed_surface_ssk": {
        "id": "crewed_surface_ssk",
        "name": "Crewed Surface / SSK",
        "short_name": "Crewed / SSK",
        "mode": "mobile_pacer",
        "sensor_type": "passive",
        "speculative": False,
        "assumption_id": "ASM-013",
        "cost_assumption_id": "ASM-016",
        "summary": "Crewed ASW frigate or diesel-electric SSK with larger passive sonar bubble but constrained quiet tracking speed.",
        "unit_cost_usd": 45_000_000.0,  # [ASM-016] Placeholder mission-allocated capital share per stationed hull
        "expendable_unit_cost_usd": 0.0,
        "cost_unit_label": "per hull alloc.",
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
                value=12.0,  # [ASM-013] Quiet towed/hull sonar tracking ceiling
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
                value=12.0,  # [ASM-013] Larger organic sonar aperture
                min_val=4.0,
                max_val=30.0,
                step=0.5,
                unit="km",
                assumption_id="ASM-013",
                description="Nominal passive sonar tracking bubble radius.",
            ),
            "n_station": ParamRange(
                key="n_station",
                label="Stationed Hulls (n_station)",
                value=2.0,  # [ASM-013]
                min_val=1.0,
                max_val=8.0,
                step=1.0,
                unit="hulls",
                assumption_id="ASM-013",
                description="Crewed units distributed behind picket across corridor width W.",
            ),
            "standby_offset_km": ParamRange(
                key="standby_offset_km",
                label="Standby Line Offset",
                value=12.0,  # [ASM-013]
                min_val=2.0,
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
        "short_name": "Rocket Sensor*",
        "mode": "rocket_sensor",
        "sensor_type": "passive",
        "speculative": True,  # [ASM-015]
        "assumption_id": "ASM-015",
        "cost_assumption_id": "ASM-016",
        "summary": "Speculative / high-cost boost-glide rocket delivering rapid-splash static acoustic sensors ahead of AOU growth [ASM-015].",
        "unit_cost_usd": 2_000_000.0,  # [ASM-016] Launcher battery readiness allocation
        "expendable_unit_cost_usd": 1_200_000.0,  # [ASM-015, ASM-016] High speculative cost per rocket-sensor round
        "cost_unit_label": "battery + rounds",
        "params": {
            "v_sprint_knots": ParamRange(
                key="v_sprint_knots",
                label="Rocket Insertion Speed (v_sprint)",
                value=1200.0,  # [ASM-015] ~Mach 1.8 average boost-glide delivery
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
                value=0.0,  # [ASM-015] Static splashed sensor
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
            "n_station": ParamRange(
                key="n_station",
                label="Launcher Batteries (n_station)",
                value=1.0,  # [ASM-015]
                min_val=1.0,
                max_val=4.0,
                step=1.0,
                unit="batteries",
                assumption_id="ASM-015",
                description="Standoff launcher batteries supporting corridor width W.",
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
        DEFAULT_ARRAY_LENGTH_M,
        DEFAULT_NODE_COUNT,
        DEFAULT_ETA,
        DEFAULT_V_QUIET_KNOTS,
        DEFAULT_V_SPRINT_SUB_KNOTS,
        DEFAULT_K_ACOUSTIC_SPRINT,
        DEFAULT_C_FIXED_USD,
        DEFAULT_C_PER_METER_USD,
        DEFAULT_D_PROSECUTE_KM,
        DEFAULT_R0_AOU_KM,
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
            "uuv_comm_surface_s": UUV_COMM_SURFACE_S,  # [ASM-014]
            "uuv_min_leg_dwell_s": UUV_MIN_LEG_DWELL_S,  # [ASM-014]
            "active_sonar_sprint_factor": ACTIVE_SONAR_SPRINT_FACTOR,  # [ASM-009]
        },
    }
