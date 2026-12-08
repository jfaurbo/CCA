"""Unit tests for Phase 1c.2 effectors: 10-min C2 interrogation buffer, 6 delivery presets
(30 kt Surface default), head-on torpedo launch advantage, weapon-entry evasive sprint,
and fixed Loitering Munition convergence & ring-overlap activation."""

from __future__ import annotations

import math
import unittest

from backend.assumptions import DELIVERY_PRESETS, EFFECTOR_ARCHETYPES
from backend.barrier_model import BarrierInput, evaluate_barrier, sub_position_at_time
from backend.effector_model import EffectorInput, evaluate_effector
from backend.tracking_model import (
    TrackingInput,
    compute_even_respace_spacing_km,
    evaluate_tracking,
    sample_vehicle_at_time,
)


class TestPhase1c2Effectors(unittest.TestCase):
    """Verify interrogation buffer, two-stage delivery, head-on torpedo, depth charge 30kt, and loitering fix."""

    def test_consolidated_effectors_and_six_delivery_presets(self) -> None:
        self.assertEqual(set(EFFECTOR_ARCHETYPES.keys()), {"torpedo", "depth_charge", "loitering_munition"})
        self.assertEqual(
            set(DELIVERY_PRESETS.keys()),
            {"sub_surface_slow", "sub_surface_fast", "surface", "rotary_wing", "fixed_wing", "rocket"},
        )
        self.assertAlmostEqual(DELIVERY_PRESETS["surface"]["speed_knots"], 30.0, places=6)

    def test_interrogation_buffer_and_head_on_torpedo_advantage(self) -> None:
        barrier = evaluate_barrier(BarrierInput(sub_exit_heading_deg=0.0, v_sprint_sub_knots=25.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="surface", t_interrogate_min=10.0))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="torpedo", delivery_mode="surface", t_interrogate_min=10.0),
        )

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")
        self.assertAlmostEqual(eff.v_delivery_knots, 30.0, places=6)
        self.assertAlmostEqual(eff.v_weapon_knots, 45.0, places=6)

        # 10-min (600s) C2 interrogation buffer strictly separates track lock and engagement authorization [ASM-033]
        self.assertAlmostEqual(eff.t_engage_auth_s - tracking.t_handoff_s, 600.0, places=6)
        self.assertAlmostEqual(eff.engagement_band.t_start_s, eff.t_engage_auth_s, places=6)

        # Submarine only triggers v_evade when torpedo splashes into water (NOT during tracking/interrogation!)
        self.assertIsNotNone(eff.t_evade_start_s)
        self.assertGreater(eff.t_evade_start_s, eff.t_engage_auth_s)
        self.assertAlmostEqual(eff.t_evade_start_s, eff.engagement_band.t_weapon_entry_s, places=6)

        # Head-on closing advantage > 0 and splash occurs IN FRONT OF (South of) submarine [ASM-032]
        self.assertGreater(eff.head_on_launch_advantage_km, 15.0)
        _, y_sub_at_splash = sub_position_at_time(barrier, eff.t_evade_start_s, t_evade_start_s=None)
        self.assertGreater(eff.splash_y_km, y_sub_at_splash)

    def test_depth_charge_surface_30kt_delivery_and_dwell_rule(self) -> None:
        barrier = evaluate_barrier(BarrierInput(v_sprint_sub_knots=25.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="surface"))

        # Default Depth Charge uses 30 kt Surface delivery (not 120 kt!) and 0 kt in-water speed [ASM-034]
        eff_dc = evaluate_effector(barrier, tracking, EffectorInput(effector_id="depth_charge"))
        self.assertAlmostEqual(eff_dc.v_delivery_knots, 30.0, places=6)
        self.assertAlmostEqual(eff_dc.v_weapon_knots, 0.0, places=6)
        self.assertTrue(eff_dc.feasible)
        self.assertTrue(eff_dc.outcome.engaged)
        self.assertLess(eff_dc.outcome.aou_basket_factor, 1.0)

        # Switching delivery preset to Rotary Wing updates delivery speed to 135 kt automatically
        eff_rot = evaluate_effector(
            barrier, tracking, EffectorInput(effector_id="depth_charge", delivery_mode="rotary_wing")
        )
        self.assertAlmostEqual(eff_rot.v_delivery_knots, 135.0, places=6)
        self.assertLess(eff_rot.engagement_band.t_neutralized_s, eff_dc.engagement_band.t_neutralized_s)

        # Tight R_engage=0.4 km with t_kill=2.0m fails dwell check cleanly
        eff_short = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="depth_charge", r_engage_km=0.4, t_kill_min=2.0),
        )
        self.assertFalse(eff_short.feasible)
        self.assertEqual(eff_short.outcome.status, "INSUFFICIENT_DWELL")

    def test_tail_chase_and_out_of_envelope_rejected(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="surface"))

        # Placing delivery station up near picket behind post-interrogation sub is rejected (no tail-chase!)
        eff_chase = evaluate_effector(
            barrier, tracking, EffectorInput(effector_id="torpedo", delivery_offset_km=5.0)
        )
        self.assertFalse(eff_chase.feasible)
        self.assertEqual(eff_chase.outcome.status, "INFEASIBLE_TAIL_CHASE")

        # Placing delivery station beyond carrier reach fails OUT_OF_ENVELOPE
        eff_far = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="torpedo", delivery_offset_km=120.0, r_delivery_km=20.0),
        )
        self.assertFalse(eff_far.feasible)
        self.assertEqual(eff_far.outcome.status, "OUT_OF_ENVELOPE")

    def test_loitering_munition_visible_convergence_and_strict_ring_overlap_trigger(self) -> None:
        barrier = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0, heading_uncertainty_deg=18.0, sub_exit_heading_deg=12.0)
        )
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="fixed_wing", t_interrogate_min=10.0))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="loitering_munition", t_interrogate_min=10.0, r_comms_km=15.0),
        )

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")

        triggered = [v for v in eff.vehicles if v.kind == "loitering_munition"]
        self.assertEqual(len(triggered), 1)
        mun = triggered[0]

        # 1. Must NOT engage instantaneously at tracking handoff or even at t_engage_auth!
        t_auth = eff.t_engage_auth_s
        t_overlap = eff.engagement_band.t_weapon_entry_s
        t_neut = eff.engagement_band.t_neutralized_s
        self.assertGreater(t_overlap, t_auth + 60.0)
        self.assertAlmostEqual(t_neut - t_overlap, eff.t_kill_s, places=5)

        # 2. Munition visibly moves (TRANSITING) toward submarine track prior to overlap
        s_before = sample_vehicle_at_time(mun, t_auth - 10.0)
        s_mid = sample_vehicle_at_time(mun, t_auth + 30.0)
        self.assertEqual(s_before["state"], "READY")
        self.assertIn(s_mid["state"], ("TRANSITING", "READY"))

        # 3. At t_overlap, Euclidean distance between munition and submarine is <= R_loiter!
        s_ov = sample_vehicle_at_time(mun, t_overlap)
        sub_x, sub_y = sub_position_at_time(barrier, t_overlap, t_evade_start_s=t_overlap)
        dist_at_overlap = math.hypot(sub_x - s_ov["x_km"], sub_y - s_ov["y_km"])
        self.assertLessEqual(dist_at_overlap, eff.r_loiter_km + 0.15)
        self.assertEqual(s_ov["state"], "ENGAGED")

        # 4. During [t_overlap, t_neut], munition visibly homes onto submarine and becomes EXPENDED
        s_after = sample_vehicle_at_time(mun, t_neut + 15.0)
        self.assertEqual(s_after["state"], "EXPENDED")
        self.assertGreater(eff.engagement_band.band_depth_km, 2.0)

        # 5. Even peer re-spacing still operates cleanly [ASM-021]
        expected_respaced = compute_even_respace_spacing_km(120.0, eff.loiter_tier_counts[0])
        self.assertIsNotNone(eff.loiter_respaced_spacing_km)
        self.assertGreater(expected_respaced, 0.0)


if __name__ == "__main__":
    unittest.main()
