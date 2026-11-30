"""Unit tests for canonical 2-sensor Passive Detection Barrier first-principles engine."""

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
    """Verify canonical 2-sensor picket physics, geometry, and timeline math."""

    def test_nominal_and_effective_range_scaling(self) -> None:
        r_nom = compute_nominal_range_km(array_length_m=200.0, r_base_km=18.0, l_base_m=200.0, alpha=0.45)
        self.assertAlmostEqual(r_nom, 18.0, places=9)

        r_nom_double = compute_nominal_range_km(array_length_m=400.0, r_base_km=18.0, l_base_m=200.0, alpha=0.45)
        self.assertAlmostEqual(r_nom_double, 18.0 * (2.0**0.45), places=9)

        r_eff = compute_effective_range_km(r_nom, eta=0.75)
        self.assertAlmostEqual(r_eff, 13.5, places=9)

    def test_canonical_two_sensor_picket_default_scenario(self) -> None:
        result = evaluate_barrier(BarrierInput())
        # Canonical 2 sensors centered around x = 0 [ASM-017]
        self.assertEqual(result.simulated_picket_nodes, 2)
        self.assertEqual(len(result.nodes), 2)
        self.assertAlmostEqual(result.nodes[0].x_km, -10.0, places=6)
        self.assertAlmostEqual(result.nodes[1].x_km, +10.0, places=6)
        self.assertAlmostEqual(result.timeline.x_track_km, 0.0, places=6)

        self.assertAlmostEqual(result.r_nom_km, 18.0, places=6)
        self.assertAlmostEqual(result.r_eff_km, 13.5, places=6)
        self.assertAlmostEqual(result.d_km, 20.0, places=6)
        self.assertFalse(result.min_spacing_clamped)
        self.assertFalse(result.has_coverage_gap)
        self.assertEqual(len(result.overlap_lenses), 1)

        expected_chord = 2.0 * math.sqrt(13.5**2 - 10.0**2)
        self.assertAlmostEqual(result.delta_x_min_km, expected_chord, places=6)

        v_km_h = 9.0 * KNOTS_TO_KMH
        expected_t_exp_s = (expected_chord / v_km_h) * 3600.0
        self.assertAlmostEqual(result.timeline.t_exp_s, expected_t_exp_s, places=6)

        # Equivalent corridor picket nodes across W=120 km at d=20 km => 6
        self.assertEqual(result.equivalent_corridor_nodes, 6)
        # Cost fields intentionally omitted [ASM-007]
        self.assertNotIn("total_barrier_cost_usd", result.to_dict())

    def test_minimum_spacing_floor_clamping(self) -> None:
        # R_eff=13.5 => floor 0.5*R_eff = 6.75 km
        inp = BarrierInput(picket_spacing_km=4.0, array_length_m=200.0, eta=0.75)
        result = evaluate_barrier(inp)
        self.assertTrue(result.min_spacing_clamped)
        self.assertAlmostEqual(result.d_km, 6.75, places=6)
        self.assertIn("MIN_SPACING_CLAMPED", [w.code for w in result.warnings])

    def test_coverage_gap_warning_and_zero_exposure(self) -> None:
        inp = BarrierInput(picket_spacing_km=35.0, array_length_m=200.0, eta=0.75)
        result = evaluate_barrier(inp)
        self.assertTrue(result.has_coverage_gap)
        self.assertEqual(result.delta_x_min_km, 0.0)
        self.assertEqual(result.timeline.t_exp_s, 0.0)
        self.assertEqual(len(result.overlap_lenses), 0)
        self.assertIn("COVERAGE_GAP", [w.code for w in result.warnings])

        state_mid = submarine_state_at_time(result, 0.0)
        self.assertFalse(state_mid["detected"])
        self.assertEqual(state_mid["status"], "BYPASSED")

    def test_submarine_state_transitions(self) -> None:
        result = evaluate_barrier(BarrierInput())
        t_exp = result.timeline.t_exp_s

        pre = submarine_state_at_time(result, -600.0)
        self.assertEqual(pre["status"], "PRE_ENTRY")
        self.assertAlmostEqual(pre["elapsed_dwell_s"], 0.0, places=6)

        mid = submarine_state_at_time(result, t_exp * 0.4)
        self.assertTrue(mid["detected"])
        self.assertEqual(mid["status"], "DETECTED")

        post = submarine_state_at_time(result, t_exp + 300.0)
        self.assertEqual(post["status"], "CONTACT_LOST")

    def test_worst_case_chord_exact_tangency(self) -> None:
        self.assertAlmostEqual(compute_worst_case_chord_km(10.0, 20.0), 0.0, places=9)
        self.assertAlmostEqual(compute_worst_case_chord_km(10.0, 0.0), 20.0, places=9)

    def test_continuous_cavitation_curve_and_angled_evasive_trajectory(self) -> None:
        from backend.assumptions import compute_sub_acoustic_multiplier
        from backend.barrier_model import sub_position_at_time

        # Quiet floor <= 13 kt, smooth cavitation above 13 kt, capped at 2.20 [ASM-009]
        self.assertAlmostEqual(compute_sub_acoustic_multiplier(9.0), 1.0, places=9)
        self.assertAlmostEqual(compute_sub_acoustic_multiplier(13.0), 1.0, places=9)
        expected_25 = (25.0 / 13.0) ** 0.85
        self.assertAlmostEqual(compute_sub_acoustic_multiplier(25.0), expected_25, places=6)
        self.assertAlmostEqual(compute_sub_acoustic_multiplier(40.0), 2.20, places=6)

        # Post-exit turn ψ = +20° and straight-line evasive sprint on lock [ASM-009, ASM-030]
        res = evaluate_barrier(BarrierInput(sub_exit_heading_deg=20.0, v_sprint_sub_knots=25.0))
        t_exp = res.timeline.t_exp_s
        x_mid, _ = sub_position_at_time(res, t_exp * 0.5)
        self.assertAlmostEqual(x_mid, 0.0, places=6)

        x_post, y_post = sub_position_at_time(res, t_exp + 600.0, t_evade_start_s=t_exp)
        expected_dist = res.timeline.v_evade_km_s * 600.0
        self.assertAlmostEqual(x_post, expected_dist * math.sin(math.radians(20.0)), places=6)
        self.assertAlmostEqual(
            y_post,
            res.timeline.y_exit_km + expected_dist * math.cos(math.radians(20.0)),
            places=6,
        )


if __name__ == "__main__":
    unittest.main()
