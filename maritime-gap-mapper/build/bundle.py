#!/usr/bin/env python3
"""
Single-file offline bundler for Maritime Gap & Blockade Mapper.
Inlines CSS, d3-geo, zlib-compressed binary ocean graph & country metadata,
inline Web Worker solver, renderer, and app controller into:
  dist/maritime-gap-mapper.html
"""

import base64
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
CACHE_DIR = os.path.join(BASE_DIR, "data_cache")
DIST_DIR = os.path.join(BASE_DIR, "dist")
OUT_HTML = os.path.join(DIST_DIR, "maritime-gap-mapper.html")


def read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def read_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def main():
    os.makedirs(DIST_DIR, exist_ok=True)

    html = read_text(os.path.join(SRC_DIR, "index.html"))
    css = read_text(os.path.join(SRC_DIR, "styles.css"))
    d3geo = read_text(os.path.join(CACHE_DIR, "d3-geo.bundle.min.js"))
    worker_js = read_text(os.path.join(SRC_DIR, "solver_worker.js"))
    renderer_js = read_text(os.path.join(SRC_DIR, "renderer.js"))
    app_js = read_text(os.path.join(SRC_DIR, "app.js"))

    meta_b64 = read_b64(os.path.join(CACHE_DIR, "world_meta.json.zlib"))
    graph_b64 = read_b64(os.path.join(CACHE_DIR, "world_graph.bin.zlib"))

    data_js = (
        f'window.__MGM_META_B64__="{meta_b64}";\n'
        f'window.__MGM_GRAPH_B64__="{graph_b64}";\n'
    )

    # Guard against literal </script> sequences inside inline JS
    safe_worker = worker_js.replace("</script>", "<\\/script>")
    safe_renderer = renderer_js.replace("</script>", "<\\/script>")
    safe_app = app_js.replace("</script>", "<\\/script>")

    bundle = (
        html.replace("/*__INLINE_CSS__*/", css)
        .replace("/*__INLINE_WORKER__*/", safe_worker)
        .replace("/*__INLINE_D3GEO__*/", d3geo)
        .replace("/*__INLINE_DATA__*/", data_js)
        .replace("/*__INLINE_RENDERER__*/", safe_renderer)
        .replace("/*__INLINE_APP__*/", safe_app)
    )

    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(bundle)

    size_bytes = os.path.getsize(OUT_HTML)
    size_mb = size_bytes / (1024 * 1024)
    print(f"Bundled: {OUT_HTML}")
    print(f"  CSS:        {len(css)/1024:7.1f} KB")
    print(f"  d3-geo:     {len(d3geo)/1024:7.1f} KB")
    print(f"  App+Solver: {(len(worker_js)+len(renderer_js)+len(app_js))/1024:7.1f} KB")
    print(f"  Meta (b64): {len(meta_b64)/1024:7.1f} KB")
    print(f"  Graph(b64): {len(graph_b64)/1024:7.1f} KB")
    print(f"  TOTAL SIZE: {size_mb:.2f} MB ({size_bytes:,} bytes) — target < 10 MB")
    assert size_mb < 10.0, f"Bundle size {size_mb:.2f} MB exceeded 10 MB target!"


if __name__ == "__main__":
    main()
