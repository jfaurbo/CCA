# Changelog

All notable stage updates, architectural changes, and assumption register revisions are documented in this file.

## Stage 0 - Workspace Initialization
- **Summary:** Initialized the project root with foundational governance and documentation files prior to any application code.
- **Added:**
  - `PROJECT_SEED.md`: Established core objective, architectural rules, and mandatory staged execution & documentation protocol.
  - `ASSUMPTIONS.md`: Established the assumption register table structure and baseline entry `ASM-001`.
  - `CHANGELOG.md`: Initialized stage tracking log.
- **Assumptions Added/Updated:**
  - `ASM-001` (Added): Placeholder baseline establishing reduced-order fidelity (avoiding full ASMD/UWW kinematics) with explicit derating/mitigation factors to be defined in subsequent stages.

## Stage 1a - Passive Detection Barrier & Timeline Simulation (2D Bounding Box)
- **Summary:** Implemented the first-principles Python passive barrier physics/costing engine cleanly separated from a local browser UI featuring a zoomable/pannable 2D planar water bounding box, animated Yasen-M submarine marker, interactive timeline scrubber with Exposure Window Bar, and live parametric controls.
- **Added:**
  - `backend/parameters.py`: Bounded `ParamRange` parameter specification structure for future Monte Carlo extensibility without scaffolding Monte Carlo execution.
  - `backend/assumptions.py`: Centralized open-source Yasen-M baseline, detection scaling constants, spacing constraint ratios, and parametric cost defaults tagged with `ASM-xxx` / `SIMP-001`.
  - `backend/barrier_model.py`: Pure Python calculation engine implementing array-length range scaling (`R_nom`), confidence derating (`R_eff`), cookie-cutter step detection, linear picket spacing floor clamping (`d >= 0.5 * R_eff`), coverage gap detection (`d >= 2 * R_eff`), worst-case saddle chord (`Δx_min`), exposure time (`t_exp`), kinematic timeline bounds, and parametric barrier costing.
  - `backend/api.py`: Thin FastAPI transport layer serving `/api/config`, `/api/evaluate`, `/api/health`, and static frontend assets.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/canvas_renderer.js`, `frontend/timeline.js`, `frontend/app.js`: Local browser UI with zoomable/pannable 2D water bounding box, shaded overlap lenses, worst-case saddle chord, animated Yasen-M submarine with detection-state visual transitions, extensible layer pipeline with a standby Stage 1b downstream tracking overlay, interactive timeline scrubber (`1x`/`10x`/`60x`), Exposure Window Bar, and live side-panel controls/readouts.
  - `tests/test_barrier_model.py`, `tests/test_api.py`: Unit and API contract tests covering physics scaling, spacing clamping, coverage gaps, submarine state transitions, and HTTP endpoints.
  - `requirements.txt`: Minimal Python runtime dependencies (`fastapi`, `uvicorn`, `pydantic`).
- **Assumptions Added/Updated:**
  - `ASM-001` (Updated): Status moved from Placeholder to Active, linked to explicit derating in `ASM-005`.
  - `SIMP-001` (Added): Fixed Yasen-M quiet tactical transit speed baseline (`v_quiet`, default `9.0 kt`, range `4.0–20.0 kt`).
  - `ASM-002` (Added): Open-source Yasen-M (Project 885M SSGN) threat reference baseline.
  - `ASM-003` (Added): Array-length-driven nominal passive range power law (`R_nom = R_base * (L / L_base)^alpha`; `R_base = 18.0 km`, `L_base = 200.0 m`, `alpha = 0.45`).
  - `ASM-004` (Added): Cookie-cutter binary step detection model (`P_d = 1.0` inside `R_eff`, `0.0` outside).
  - `ASM-005` (Added): Confidence derating factor (`η`, default `0.75`, range `0.50–1.00`; `R_eff = η * R_nom`).
  - `ASM-006` (Added): Planar 2D linear picket geometry, spacing floor (`d >= 0.5 * R_eff`), coverage gap warning (`d >= 2 * R_eff`), and midpoint saddle crossing (`offset = d/2`).
  - `ASM-007` (Added): Parametric passive node cost heuristic (`Cost_node(L) = C_fixed + C_per_meter * L`; defaults `$1.50M` and `$3,000/m`).

## Stage 1b - Runnable Behind-Picket Tracking Distribution & Handoff Simulation
- **Summary:** Extended the Python calculation engine and 2D browser simulation with a runnable behind-picket tracking response, Submarine Speed Toggle (`Quiet` vs. `Sprint/Dash`) with passive acoustic scaling, dynamic kinematic feasibility greying across 6 tracking capability archetypes (including a calculated-density UUV Relay Field with post-leg comm-surface pop-up), linear AOU growth from `t = 0`, and automated behind-picket distribution with pass/fail handoff gating before `t_exp`.
- **Added / Updated:**
  - `backend/tracking_model.py`: Pure Python Stage 1b engine evaluating dynamic kinematic feasibility across all 6 archetypes, exact 2D constant-velocity intercept and handoff timing (`t_handoff <= t_exp`), linear AOU growth (`r_AOU(t) = r_0 + v_sub * t`), automated behind-picket stationing and UUV relay field density (`N_cols × N_rows`), UUV post-leg `COMM_SURFACE` pop-up timing, and placeholder tracking-layer costing.
  - `backend/assumptions.py` & `backend/barrier_model.py`: Added `sub_speed_mode` (`quiet` / `sprint`), sprint speed `v_sprint_sub`, passive acoustic multiplier `k_acoustic_sprint`, prosecution depth `D_prosecute`, initial AOU `r_0`, and 6 parameterized archetype presets (`Fast Aircraft + Sonobuoys`, `Helicopters (Dipping Sonar)`, `USV`, `UUV (Relay Field / Comm-Surface)`, `Crewed Surface / SSK`, `Rocket-Delivered Sensor`).
  - `backend/api.py`: Extended `/api/config` and `/api/evaluate` cleanly with Stage 1b tracking request/response fields while preserving backwards compatibility with Stage 1a payloads.
  - `frontend/stage1b_overlay.js`: Dedicated Stage 1b behind-picket canvas renderer plugged into `BarrierCanvasRenderer`'s `stage1b_tracking_overlay` hook, animating prosecution depth bounds, expanding/locked AOU rings, dispatched tracker intercepts, sonobuoy/dipping/rocket events, and UUV relay chains with `▲ SURF/COMMS` pop-up ripples.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/timeline.js`, `frontend/app.js`: Added Sub Speed Toggle, 6 dynamically greyed/disabled archetype selector cards with reason tooltips, per-archetype performance/tech-progression sliders, timeline handoff pass/fail marker and live AOU readout, and `300x` playback speed option alongside `1x`/`10x`/`60x`.
  - `tests/test_tracking_model.py` & `tests/test_api.py`: Added unit and API tests verifying speed toggle acoustic multipliers, dynamic feasibility greying, UUV relay field density and comm-surface transitions, AOU growth, handoff pass/fail gating, and speculative Rocket-Delivered Sensor tagging.
- **Assumptions Added/Updated:**
  - `ASM-002` (Updated): Added open-source Yasen-M sprint speed band (`~25–31 kt`).
  - `ASM-008` (Added): Explicit deferral of range, endurance, fuel/battery limits, weapons, and engagement mechanics to Stage 2+.
  - `ASM-009` (Added): Submarine Speed Toggle (`Quiet` vs. `Sprint/Dash`) and passive acoustic multiplier (`k_acoustic_sprint = 1.65`, active dipping sonar `1.00×`).
  - `ASM-010` (Added): Dynamic kinematic feasibility rules driving automatic option greying/disabling at current `v_sub`.
  - `ASM-011` (Added): Linear AOU growth model `r_AOU(t) = r_0 + v_sub * t` from `t = 0` detection datum (`r_0` default `2.5 km`).
  - `ASM-012` (Added): C2 cue latency (`t_cue = 120 s`), 2D constant-velocity intercept, and handoff pass/fail gate (`t_handoff <= t_exp`).
  - `ASM-013` (Added): Open-source presets and automated behind-picket distribution for MPA + Sonobuoys, Helicopters (Dipping Sonar), USV, and Crewed Surface / SSK.
  - `ASM-014` (Added): Calculated-density UUV Relay Field (`<= 1.5 * R_track_eff` spacing, no slow-UUV overtake) with `10.0 min` post-leg comm-surface pop-up cycle and `4.0 min` minimum dwell.
  - `ASM-015` (Added): Rocket-Delivered Sensor tagged experimental/speculative and high-cost (`1,200 kt` insertion, `0 kt` water tracking, `$1.20M`/round placeholder).
  - `ASM-016` (Added): Stage 1b placeholder tracking-layer unit/deployment cost heuristics.
