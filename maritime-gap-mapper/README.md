# Maritime Gap & Blockade Mapper

Self-contained, offline single-file web application (`dist/maritime-gap-mapper.html`, ~2.7 MB) that computes and visualizes the global minimum maritime barriers required to isolate any country or coalition outside configurable missile threat envelopes, and exports structured scenario JSON for the **Hybrid Fleet Capability Sizing Simulator**.

## Quick Start (100% Offline)

Open [`dist/maritime-gap-mapper.html`](dist/maritime-gap-mapper.html) directly in any modern browser via `file://` — zero server, zero internet connection, and zero external dependencies required.

## Rebuild from Source (Optional)

Requires Python 3.10+ (`numpy`, `scipy`, `shapely`) and Node.js 18+ (only at build time to fetch Natural Earth 1:50m geometry and bundle `d3-geo`):

```bash
# 1. Fetch Natural Earth 1:50m GeoJSON & build minimal d3-geo bundle (one-time)
mkdir -p data_cache
curl -sL https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson -o data_cache/ne_50m_admin_0_countries.geojson
npm --prefix data_cache install --no-save d3-geo esbuild

# 2. Build spherical Voronoi ocean graph + quantized country polygons
python3 build/build_data.py

# 3. Bundle single-file offline HTML deliverable
python3 build/bundle.py

# 4. Run Playwright 8-benchmark verification & offline audit
python3 tests/verify_benchmarks.py
```

## Module Structure

- [`PLAN.md`](PLAN.md) — UX/UI component map, spherical ocean-graph architecture, size budget, and line-tightening strategy.
- [`build/build_data.py`](build/build_data.py) — Natural Earth 1:50m → 3-tier adaptive spherical Voronoi ocean graph on $S^2$, canal exclusion (Suez/Panama/Kiel/Corinth), and 30+ natural strait portals.
- [`build/bundle.py`](build/bundle.py) — Single-file offline HTML bundler (`dist/maritime-gap-mapper.html`).
- [`src/solver_worker.js`](src/solver_worker.js) — Inline Web Worker spherical distance field, Dinic max-flow/min-cut solver, and 4-stage geodesic line tightener.
- [`src/renderer.js`](src/renderer.js) — HiDPI Canvas 2D Flat (`geoNaturalEarth1`) & 3D Globe (`geoOrthographic`) renderer, unified missile envelope & Contested Zone hatch compositor, and PNG/SVG snapshot exporter.
- [`src/app.js`](src/app.js) — Progressive interaction state machine, presets, search, role brushes, conditional controls, and Hybrid Fleet Simulator JSON export.
- [`dist/maritime-gap-mapper.html`](dist/maritime-gap-mapper.html) — Ready-to-use offline single-file deliverable (`2.69 MB`).
- [`tests/verify_benchmarks.py`](tests/verify_benchmarks.py) — Automated Playwright `file://` verification suite covering all 8 benchmarks and offline/console audit.
