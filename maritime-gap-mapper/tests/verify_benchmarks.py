#!/usr/bin/env python3
"""
Automated Playwright Verification Suite for Maritime Gap & Blockade Mapper.
Loads dist/maritime-gap-mapper.html directly via file:// protocol and verifies:
  1. Russia (0 km vs 1,500 km MRBM)
  2. China (0 km vs 1,500 km MRBM)
  3. Iran (0 km MRBM)
  4. United States (1,500 km MRBM)
  5. Russia + China Coalition (1,500 km MRBM)
  6. US (Blockader) vs Canada (Target) — All-Domain vs Surface Denial (1,500 km Blue MRBM)
  7. Switzerland (0 nm — Landlocked)
  8. Offline & UX Audit (0 network requests, 0 console errors, drawer collapse/expand, 2D/3D, < 10 MB)
"""

import json
import os
import sys
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML_PATH = os.path.join(BASE_DIR, "dist", "maritime-gap-mapper.html")
SHOT_DIR = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/4b932d2b-964e-45d8-b5de-59c53561aa3e/scratch/shots"


def print_result(title, res):
    t = res["totals_nm"]
    print(f"\n=== {title} ===")
    print(
        f"  Total Naval: {t['naval_total_nm']:.1f} nm  "
        f"(Chokepoints: {t['naval_chokepoint_nm']:.1f} nm | "
        f"Cordons: {t['naval_open_ocean_cordon_nm']:.1f} nm | "
        f"Land-Denied: {t['land_denied_coverage_nm']:.1f} nm)  "
        f"[{res['solveMs']} ms, landlocked={res['isLandlocked']}]"
    )
    for g in res["gaps"][:12]:
        print(
            f"    {g['gap_id']} | {g['label']:34s} | {g['type']:17s} | "
            f"{g['length_nm']:7.1f} nm | {g['anchor_a']['iso3']}({g['anchor_a']['role']}) <-> {g['anchor_b']['iso3']}({g['anchor_b']['role']}) | pts={len(g['geometry']['coordinates'])}"
        )
    if len(res["gaps"]) > 12:
        print(f"    ... +{len(res['gaps']) - 12} more gaps")


def main():
    os.makedirs(SHOT_DIR, exist_ok=True)
    size_mb = os.path.getsize(HTML_PATH) / (1024 * 1024)
    print(f"Target file: {HTML_PATH} ({size_mb:.2f} MB)")
    assert size_mb < 10.0, f"File size {size_mb:.2f} MB exceeds 10 MB!"

    console_errors = []
    network_requests = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()

        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on(
            "request",
            lambda req: network_requests.append(req.url)
            if not req.url.startswith("file://") and not req.url.startswith("blob:") and not req.url.startswith("data:")
            else None,
        )

        page.goto(f"file://{HTML_PATH}", wait_until="load")
        page.wait_for_function("() => window.__MGM_API__ && window.__MGM_API__.isReady === true", timeout=15000)
        print("Booted cleanly via file:// !")

        def run_case(title, opts, shot_name=None):
            res = page.evaluate("(opts) => window.__MGM_API__.setScenarioAndWait(opts)", opts)
            print_result(title, res)
            assert res["solveMs"] < 1500, f"Solve time {res['solveMs']}ms exceeded 1.5s budget!"
            if shot_name:
                page.wait_for_timeout(150)
                page.screenshot(path=os.path.join(SHOT_DIR, shot_name))
            return res

        # 1. Russia: 0 km vs 1,500 km MRBM
        r_rus0 = run_case("1a. Russia (0 km MRBM)", {"targets": ["RUS"], "mrbmTargetKm": 0}, "01a_russia_0km.png")
        r_rus1500 = run_case("1b. Russia (1,500 km MRBM)", {"targets": ["RUS"], "mrbmTargetKm": 1500}, "01b_russia_1500km.png")
        assert r_rus0["totals_nm"]["naval_total_nm"] > 200
        assert r_rus1500["totals_nm"]["naval_total_nm"] > r_rus0["totals_nm"]["naval_total_nm"]

        # 2. China: 0 km vs 1,500 km MRBM
        r_chn0 = run_case("2a. China (0 km MRBM)", {"targets": ["CHN"], "mrbmTargetKm": 0}, "02a_china_0km.png")
        r_chn1500 = run_case("2b. China (1,500 km MRBM)", {"targets": ["CHN"], "mrbmTargetKm": 1500}, "02b_china_1500km.png")
        assert r_chn0["totals_nm"]["naval_total_nm"] > 200
        assert r_chn1500["totals_nm"]["naval_total_nm"] > r_chn0["totals_nm"]["naval_total_nm"]

        # 3. Iran: 0 km MRBM
        r_irn0 = run_case("3. Iran (0 km MRBM)", {"targets": ["IRN"], "mrbmTargetKm": 0}, "03_iran_0km.png")
        assert r_irn0["totals_nm"]["naval_total_nm"] > 100

        # 4. United States: 1,500 km MRBM (2D + 3D check)
        r_usa1500 = run_case("4. United States (1,500 km MRBM)", {"targets": ["USA"], "mrbmTargetKm": 1500}, "04_usa_1500km.png")
        assert r_usa1500["totals_nm"]["naval_open_ocean_cordon_nm"] > 1000

        # 5. Russia + China Coalition (1,500 km MRBM)
        r_rc1500 = run_case(
            "5. Russia + China Coalition (1,500 km MRBM)",
            {"targets": ["RUS", "CHN"], "mrbmTargetKm": 1500},
            "05_rus_chn_1500km.png",
        )
        # Combined coalition should be strictly LESS than sum of individual Russia + China barriers (redundant internal gaps removed!)
        sum_indiv = r_rus1500["totals_nm"]["naval_total_nm"] + r_chn1500["totals_nm"]["naval_total_nm"]
        print(f"  Coalition synergy check: RUS+CHN={r_rc1500['totals_nm']['naval_total_nm']:.1f} nm < RUS+CHN_indiv={sum_indiv:.1f} nm")
        assert r_rc1500["totals_nm"]["naval_total_nm"] < sum_indiv

        # 6. US (Blockader) vs Canada (Target) — Progressive Disclosure + All-Domain vs Surface Denial
        # First confirm Blockader controls are HIDDEN when no Blockader exists
        block_panel_hidden = page.evaluate("() => !document.getElementById('blockader-controls-panel').classList.contains('visible')")
        assert block_panel_hidden, "Blockader controls should be hidden when no Blockader is painted!"

        r_us_can_all = run_case(
            "6a. US vs Canada — All-Domain",
            {"targets": ["CAN"], "blockaders": ["USA"], "mrbmTargetKm": 0, "mrbmBlockaderKm": 1500, "containmentDomain": "all_domain"},
            "06a_us_canada_all_domain.png",
        )
        block_panel_visible = page.evaluate("() => document.getElementById('blockader-controls-panel').classList.contains('visible')")
        assert block_panel_visible, "Blockader controls should appear once US is painted Blockader!"

        r_us_can_sd = run_case(
            "6b. US vs Canada — Surface Denial (1,500 km Blue MRBM)",
            {"targets": ["CAN"], "blockaders": ["USA"], "mrbmTargetKm": 0, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
            "06b_us_canada_surface_denial.png",
        )
        assert r_us_can_sd["totals_nm"]["naval_total_nm"] < r_us_can_all["totals_nm"]["naval_total_nm"]
        assert r_us_can_sd["totals_nm"]["land_denied_coverage_nm"] > 100

        # Also test Contested Zone visual (Target 1,000 km + Blockader 1,500 km Surface Denial)
        run_case(
            "6c. US vs Canada — Contested Zone Visual (1,000 km Red + 1,500 km Blue)",
            {"targets": ["CAN"], "blockaders": ["USA"], "mrbmTargetKm": 1000, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
            "06c_contested_zone.png",
        )

        # 7. Switzerland (0 nm — Landlocked)
        r_che = run_case("7. Switzerland (Landlocked)", {"targets": ["CHE"], "mrbmTargetKm": 0}, "07_switzerland.png")
        assert r_che["isLandlocked"] is True
        assert r_che["totals_nm"]["naval_total_nm"] == 0
        pill_text = page.locator("#hero-status-pill").inner_text()
        assert "Landlocked" in pill_text, f"Expected Landlocked badge, got: {pill_text}"

        # 7b. Polar & Intercontinental Shift: Australia vs South Africa (2,500 km Red MRBM, All-Domain vs Surface Denial)
        r_zaf_0 = run_case("7b-1. South Africa (0 km MRBM)", {"targets": ["ZAF"], "mrbmTargetKm": 0})
        r_zaf_2500 = run_case("7b-2. South Africa (2,500 km MRBM)", {"targets": ["ZAF"], "mrbmTargetKm": 2500}, "07b_zaf_2500km.png")
        r_aus_zaf_sd = run_case(
            "7b-3. Australia vs South Africa — Surface Denial (2,500 km Red / 1,500 km Blue)",
            {"targets": ["ZAF"], "blockaders": ["AUS"], "mrbmTargetKm": 2500, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
            "07b_aus_vs_zaf_sd.png",
        )
        # Verify barriers snap to intercontinental chokepoints (Brazil-W.Africa + Drake Passage + Sri Lanka/Australia-Antarctica) instead of hugging a 9,000+ nm bubble!
        assert r_zaf_2500["totals_nm"]["naval_total_nm"] < 7000, f"ZAF 2500km failed to snap to global chokepoints: {r_zaf_2500['totals_nm']}"
        assert r_aus_zaf_sd["totals_nm"]["naval_total_nm"] < r_zaf_2500["totals_nm"]["naval_total_nm"]
        assert r_aus_zaf_sd["totals_nm"]["land_denied_coverage_nm"] > 1000
        zaf_isos = {g["anchor_a"]["iso3"] for g in r_aus_zaf_sd["gaps"]} | {g["anchor_b"]["iso3"] for g in r_aus_zaf_sd["gaps"]}
        assert "BRA" in zaf_isos and "ATA" in zaf_isos and "LKA" in zaf_isos, f"Expected BRA/ATA/LKA intercontinental anchors, got: {zaf_isos}"

        # 7c. Archipelagic Waterways & Homotopy Regression Suite (Palk Strait, Falklands War, Canada Coastline Clearance)
        r_bgd_sd = run_case(
            "7c-1. Bangladesh (1,500 km) vs Indonesia (1,500 km Surface Denial) — Palk Strait Preservation",
            {"targets": ["BGD"], "blockaders": ["IDN"], "mrbmTargetKm": 1500, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
        )
        palk_gaps = [g for g in r_bgd_sd["gaps"] if "Palk" in g["label"]]
        assert len(palk_gaps) == 1, f"Expected exactly 1 Palk Strait gap, got: {r_bgd_sd['gaps']}"

        r_arg_only = run_case(
            "7c-2. Argentina (0 km) vs UK",
            {"targets": ["ARG"], "blockaders": ["GBR"], "mrbmTargetKm": 0, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
        )
        r_arg_flk = run_case(
            "7c-3. Argentina + Falklands (0 km) vs UK — Homotopy Wrap",
            {"targets": ["ARG", "FLK"], "blockaders": ["GBR"], "mrbmTargetKm": 0, "mrbmBlockaderKm": 1500, "containmentDomain": "surface_denial"},
        )
        assert r_arg_flk["totals_nm"]["naval_total_nm"] > r_arg_only["totals_nm"]["naval_total_nm"] + 80, \
            f"Expected ARG+FLK wrap around Falklands to exceed ARG-only: {r_arg_flk['totals_nm']} vs {r_arg_only['totals_nm']}"

        bering_gaps = [g for g in r_us_can_all["gaps"] if "Bering" in g["label"]]
        assert len(bering_gaps) == 1, f"Expected exactly 1 Bering Strait gap (no duplicate), got: {bering_gaps}"
        assert r_us_can_all["totals_nm"]["naval_open_ocean_cordon_nm"] > 1500, \
            f"Canada Atlantic cordon should wrap outside Nova Scotia & Newfoundland (>1500 nm), got: {r_us_can_all['totals_nm']}"

        # 8. UX Audit: 3D Globe + Dark Mode + Drawer Collapse/Expand + Export JSON Schema
        run_case("8a. NATO vs Russia (3D Globe + Tactical Dark)", {"targets": ["RUS"], "blockaders": ["USA", "CAN", "GBR", "FRA", "NOR", "GRL", "ISL", "DNK", "TUR"], "mrbmTargetKm": 1500})
        page.evaluate("() => { window.__MGM_API__.setProjection('3d'); window.__MGM_API__.setTheme('dark'); }")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOT_DIR, "08_3d_globe_dark.png"))

        # Test drawer collapse & expand
        page.evaluate("() => window.__MGM_API__.setDrawerOpen(false)")
        page.wait_for_timeout(280)
        collapsed = page.evaluate("() => document.getElementById('inspector-drawer').classList.contains('collapsed')")
        assert collapsed is True
        page.evaluate("() => window.__MGM_API__.setDrawerOpen(true)")
        page.wait_for_timeout(280)
        expanded = page.evaluate("() => !document.getElementById('inspector-drawer').classList.contains('collapsed')")
        assert expanded is True

        # Verify Export JSON schema completeness
        exp = page.evaluate("() => window.__MGM_API__.getExportJSON()")
        for key in ("scenario_id", "containment_domain", "targets", "target_allies", "blockaders", "mrbm_target_km", "mrbm_blockader_km", "totals_nm", "gaps"):
            assert key in exp, f"Missing export key: {key}"
        if exp["gaps"]:
            g0 = exp["gaps"][0]
            for gk in ("gap_id", "label", "type", "length_nm", "anchor_a", "anchor_b", "geometry"):
                assert gk in g0, f"Missing gap key: {gk}"

        browser.close()

    print("\n=== OFFLINE & ERROR AUDIT ===")
    print(f"  External network requests: {len(network_requests)} {network_requests}")
    print(f"  Console/Page errors:       {len(console_errors)} {console_errors}")
    print(f"  HTML file size:            {size_mb:.2f} MB (< 10 MB OK)")
    assert len(network_requests) == 0, f"Unexpected network requests: {network_requests}"
    assert len(console_errors) == 0, f"Console errors encountered: {console_errors}"
    print("\nALL 8 BENCHMARKS PASSED!")


if __name__ == "__main__":
    main()
