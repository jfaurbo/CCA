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
  - `backend/parameters.py`, `backend/assumptions.py`, `backend/barrier_model.py`, `backend/api.py`, `requirements.txt`.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/canvas_renderer.js`, `frontend/timeline.js`, `frontend/app.js`.
  - `tests/test_barrier_model.py`, `tests/test_api.py`.
- **Assumptions Added/Updated:**
  - `ASM-001` (Updated), `SIMP-001` (Added), `ASM-002` through `ASM-007` (Added).

## Stage 1b - Runnable Behind-Picket Tracking Distribution & Handoff Simulation
- **Summary:** Extended the Python calculation engine and 2D browser simulation with a runnable behind-picket tracking response, Submarine Speed Toggle (`Quiet` vs. `Sprint/Dash`) with passive acoustic scaling, dynamic kinematic feasibility greying across 6 tracking capability archetypes (including a UUV Relay Field with post-leg comm-surface pop-up), linear AOU growth from `t = 0`, and automated behind-picket distribution with pass/fail handoff gating before `t_exp`.
- **Added / Updated:**
  - `backend/tracking_model.py`, `backend/assumptions.py`, `backend/barrier_model.py`, `backend/api.py`.
  - `frontend/stage1b_overlay.js`, `frontend/index.html`, `frontend/styles.css`, `frontend/timeline.js`, `frontend/app.js`.
  - `tests/test_tracking_model.py`, `tests/test_api.py`.
- **Assumptions Added/Updated:**
  - `ASM-002` (Updated), `ASM-008` through `ASM-016` (Added).

## Stage 1b.1 - UI Architecture, Honest Handoff, 2-Helo Leapfrog & Tapered UUV Field Refinements
- **Summary:** Refined Stage 1b UI and underlying physics based on operational review: expanded the 2D ocean canvas full-bleed with automatic fit-view, added click-to-configure hit-testing on all screen elements, reorganized the right panel into 4 tabs (`Threat`, `Capabilities`, `Outputs`, `Setup`) with per-archetype dropdown accordions, removed cost modeling (deferred to Stage 2+), simplified the picket to the canonical 2-sensor unit cell with analytically calculated behind-picket counts, enforced honest standby launch timing (no starting at `t_exp`), added transparent vehicle travel trails with disengaged desaturation, upgraded helicopters to an alternating 2-helo dipping leapfrog (max 1–2 rings active), and upgraded the UUV field to trajectory-aware front-to-back tapering.
- **Changed:**
  - `backend/barrier_model.py`: Refactored to canonical 2-sensor picket (`P-01`, `P-02`) separated by `d`, centered at `x = 0`; removed active cost calculations.
  - `backend/tracking_model.py`: Replaced manual station counts with analytically calculated behind-picket spacing (`S_lat`) and count (`N_behind`) optimized to intercept just prior to `t_exp` from honest standby positions; implemented `HELO-A` / `HELO-B` alternating dipping leapfrog tracks (only 1–2 range rings active at any time); implemented trajectory-aware tapered UUV relay field (`R_capture(r) = R_track_eff + Δy_r · (v_uuv / v_sub)`) with lateral intercept trails; removed manual `D_prosecute` and cost calculations; added MPA `ASM-020` ladder-track Stage 2 note.
  - `backend/assumptions.py` & `backend/api.py`: Updated schema and endpoints to match canonical 2-sensor picket, shared setup variables (`W`, `D`, `r_0`, `t_cue`), and per-archetype capability parameters without cost or `D_prosecute`.
  - `frontend/canvas_renderer.js` & `frontend/stage1b_overlay.js`: Full-bleed edge-to-edge ocean grid with automatic Fit View on load/resize, clickable hit-targets on every asset, width-aware offset vehicle nameplates (zero icon occlusion), transparent accumulated travel paths, and automatic desaturation for disengaged vehicles/sensors.
  - `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`: Reorganized right panel into 4 tabs (`Threat`, `Capabilities`, `Outputs`, `Setup`) with expandable dropdown accordions for each tracking sensor (dynamically greyed when infeasible) and shared scenario parameters moved into `Setup`.
  - `tests/test_barrier_model.py`, `tests/test_tracking_model.py`, `tests/test_api.py`: Updated and expanded all 16 tests to cover canonical 2-sensor symmetry, zero cost fields, honest standby intercept, 2-helo max-2-ring invariant, and tapered UUV field counts.
- **Assumptions Added/Updated:**
  - `ASM-007` & `ASM-016` (Updated → `Deferred (Stage 2+)`): Costing deferred until range, endurance, and engagement sizing are established.
  - `ASM-012`, `ASM-013`, `ASM-014` (Updated): Honest standby launch, 2-helo leapfrog, and post-leg comm-surface desaturation.
  - `ASM-017` (Added): Canonical 2-sensor picket symmetry and analytically calculated behind-line counts.
  - `ASM-018` (Added): Trajectory-aware UUV field tapering using lateral intercept lead time.
  - `ASM-019` (Added): Removal of manual `D_prosecute`; true prosecution depth deferred to Stage 2+ engagement/destroy modeling.
  - `ASM-020` (Added → `Deferred (Stage 2+)`): MPA ladder-track range overhead for sonobuoy seeding reserved for Stage 2+ vehicle range characterization.
