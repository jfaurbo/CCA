# Project: Hybrid Fleet First-Principles Costing Model

## Core Objective
Build a staged, first-principles Python + local web application for hybrid fleet costing and capability-requirement sizing, driven exclusively by open-source data.

## Architectural Rules
- **Backend / Frontend Split:** Python calculation engine cleanly separated from a local browser UI.
- **Map Interface:** Zoomable map displaying capability pins (sensor/effector needs at geographic locations — NOT specific hulls or UXVs).
- **Parametric Controls:** Toggleable threat selector; per-capability sliders covering performance bounds, option space, and future tech progression.
- **Reduced-Order Fidelity:** Deliberately avoid full ASMD/UWW kinematic/engagement simulation complexity. Apply explicit derating/mitigation factors to account for lower resolution.
- **Reverse-Engineering Outputs:** Model assumptions and slider outputs must translate back into threshold hardware/system specifications (e.g., required sonar size/performance) and cost estimates.
- **Future Extensibility:** Structure parameters as distributions/ranges so Monte Carlo sweeps can be layered in at a later stage without rewriting core math.

## Documentation & Workflow Protocol (Mandatory)
1. **Staged Execution:** Build strictly one stage at a time. Do not scaffold future stages (e.g., Monte Carlo) until instructed.
2. **Assumption Register (`ASSUMPTIONS.md`):** Every simplification, derating factor, open-source baseline, and heuristic must be logged with an ID (`ASM-001`), rationale, and value before or alongside code changes.
3. **Traceability:** Tag any hardcoded model constants or derating multipliers in Python with their `ASM-xxx` ID.
4. **Stage Log (`CHANGELOG.md`):** After each stage, append a concise summary of what changed, why, and which assumptions were added/updated.
