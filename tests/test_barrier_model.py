"""Unit tests for Stage 1a Passive Detection Barrier first-principles engine."""

from __future__ import annotations

import math
import unittest

from backend.assumptions import KNOTS_TO_KMH
from backend.barrier_model import (
    BarrierInput,
    compute_effective_range_km,
    compute_nominal_range_km,
    compute_worst_case_chord_km,
    evaluate_barrier,
    submarine_state_at_time,
)


class TestBarrierPhysics(unittest.TestCase):
    """Verify first-principles physics, geometry, timeline, and costing math."""

    def test_nominal_and_effective_range_scaling(self) -> None:
        # Reference length L = L_base should recover R_base exactly [ASM-003]
        r_nom = compute_nominal_range_km(array_length_m=200.0, r_base_km=18.0, l_base_m=200.0, alpha=0.45)
        self.assertAlmostEqual(r_nom, 18.0, places=9)

        # Doubling aperture should scale by 2^alpha
        r_nom_double = compute_nominal_range_km(array_length_m=400.0, r_base_km=18.0, l_base_m=200.0, alpha=0.45)
        self.assertAlmostEqual(r_nom_double, 18.0 * (2.0**0.45), places=9)

        # Confidence derating [ASM-005]
        r_eff = compute_effective_range_km(r_nom, eta=0.75)
        self.assertAlmostEqual(r_eff, 13.5, places=9)

    def test_default_scenario_geometry_and_exposure(self) -> None:
        result = evaluate_barrier(BarrierInput())
        # Defaults: W=120, D=80, L=200, N=6, eta=0.75, v_quiet=9.0 kt
        self.assertAlmostEqual(result.r_nom_km, 18.0, places=6)
        self.assertAlmostEqual(result.r_eff_km, 13.5, places=6)
        self.assertEqual(result.effective_n, 6)
        self.assertFalse(result.min_spacing_clamped)
        self.assertFalse(result.has_coverage_gap)
        self.assertAlmostEqual(result.d_km, 20.0, places=6)
        self.assertAlmostEqual(result.d_over_r_eff, 20.0 / 13.5, places=6)

        expected_chord = 2.0 * math.sqrt(13.5**2 - 10.0**2)
        self.assertAlmostEqual(result.delta_x_min_km, expected_chord, places=6)

        # Exposure time t_exp = delta_x_min / v_quiet [SIMP-001]
        v_km_h = 9.0 * KNOTS_TO_KMH
        expected_t_exp_s = (expected_chord / v_km_h) * 3600.0
        self.assertAlmostEqual(result.timeline.t_exp_s, expected_t_exp_s, places=6)
        self.assertAlmostEqual(result.timeline.t_entry_s, 0.0, places=9)
        self.assertAlmostEqual(result.timeline.t_exit_s, expected_t_exp_s, places=6)
        self.assertLess(result.timeline.t_start_s, 0.0)
        self.assertGreater(result.timeline.t_end_s, expected_t_exp_s)

        # Central saddle between node 2 (50 km) and node 3 (70 km) is at x = 60 km
        self.assertAlmostEqual(result.timeline.x_track_km, 60.0, places=6)
        self.assertEqual(len(result.nodes), 6)
        self.assertEqual(len(result.overlap_lenses), 5)

        # Costing [ASM-007]: C_fixed=$1.5M + $3,000 * 200m = $2.1M/node * 6 = $12.6M
        self.assertAlmostEqual(result.cost_per_node_usd, 2_100_000.0, places=2)
        self.assertAlmostEqual(result.total_array_length_m, 1200.0, places=2)
        self.assertAlmostEqual(result.total_barrier_cost_usd, 12_600_000.0, places=2)

    def test_minimum_spacing_floor_clamping(self) -> None:
        # W=100 km, R_eff=13.5 km => d_min = 6.75 km => N_max = floor(100 / 6.75) = 14
        inp = BarrierInput(corridor_width_km=100.0, node_count=25, array_length_m=200.0, eta=0.75)
        result = evaluate_barrier(inp)
        self.assertTrue(result.min_spacing_clamped)
        self.assertEqual(result.requested_n, 25)
        self.assertEqual(result.effective_n, 14)
        self.assertGreaterEqual(result.d_km, 0.5 * result.r_eff_km - 1e-9)
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("MIN_SPACING_CLAMPED", warning_codes)

    def test_coverage_gap_warning_and_zero_exposure(self) -> None:
        # W=200 km, N=4 => d=50 km >= 2 * R_eff (27 km)
        inp = BarrierInput(corridor_width_km=200.0, node_count=4, array_length_m=200.0, eta=0.75)
        result = evaluate_barrier(inp)
        self.assertTrue(result.has_coverage_gap)
        self.assertEqual(result.delta_x_min_km, 0.0)
        self.assertEqual(result.timeline.t_exp_s, 0.0)
        self.assertEqual(len(result.overlap_lenses), 0)
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("COVERAGE_GAP", warning_codes)

        # Submarine should be marked BYPASSED throughout transit
        state_mid = submarine_state_at_time(result, 0.0)
        self.assertFalse(state_mid["detected"])
        self.assertEqual(state_mid["status"], "BYPASSED")

    def test_single_node_and_narrow_corridor_edge_case(self) -> None:
        # Corridor width W=5 km < 0.5 * R_eff (6.75 km)
        inp = BarrierInput(corridor_width_km=5.0, node_count=3, array_length_m=200.0, eta=0.75)
        result = evaluate_barrier(inp)
        self.assertTrue(result.min_spacing_clamped)
        self.assertEqual(result.effective_n, 1)
        self.assertAlmostEqual(result.d_km, 0.5 * result.r_eff_km, places=6)
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("CORRIDOR_NARROWER_THAN_FLOOR", warning_codes)

    def test_submarine_state_transitions(self) -> None:
        result = evaluate_barrier(BarrierInput())
        t_exp = result.timeline.t_exp_s

        pre = submarine_state_at_time(result, -600.0)
        self.assertFalse(pre["detected"])
        self.assertEqual(pre["status"], "PRE_ENTRY")
        self.assertAlmostEqual(pre["elapsed_dwell_s"], 0.0, places=6)
        self.assertAlmostEqual(pre["remaining_dwell_s"], t_exp, places=6)

        mid = submarine_state_at_time(result, t_exp * 0.4)
        self.assertTrue(mid["detected"])
        self.assertEqual(mid["status"], "DETECTED")
        self.assertAlmostEqual(mid["elapsed_dwell_s"], t_exp * 0.4, places=6)
        self.assertAlmostEqual(mid["remaining_dwell_s"], t_exp * 0.6, places=6)

        post = submarine_state_at_time(result, t_exp + 300.0)
        self.assertFalse(post["detected"])
        self.assertEqual(post["status"], "CONTACT_LOST")
        self.assertAlmostEqual(post["elapsed_dwell_s"], t_exp, places=6)
        self.assertAlmostEqual(post["remaining_dwell_s"], 0.0, places=6)

    def test_worst_case_chord_exact_tangency(self) -> None:
        # At d = 2 * R_eff, chord is exactly 0
        self.assertAlmostEqual(compute_worst_case_chord_km(10.0, 20.0), 0.0, places=9)
        # At d = 0, chord is 2 * R_eff
        self.assertAlmostEqual(compute_worst_case_chord_km(10.0, 0.0), 20.0, places=9)


if __name__ == "__main__":
    unittest.main()
