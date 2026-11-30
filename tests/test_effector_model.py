"""Unit tests for Phase 1c.1 effectors: straight-line evasive sprint, R_engage dwell rule, and loitering R_comms."""

from __future__ import annotations

import math
import unittest

from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.effector_model import EffectorInput, evaluate_effector
from backend.tracking_model import (
    TrackingInput,
    compute_even_respace_spacing_km,
    evaluate_tracking,
    sample_vehicle_at_time,
)


class TestPhase1cEffectors(unittest.TestCase):
    """Verify straight-line evasive sprint, R_launch + R_engage dwell hit rule, and loitering field."""

    def test_torpedo_derived_engagement_band_against_evasive_sprint(self) -> None:
        barrier = evaluate_barrier(BarrierInput(sub_exit_heading_deg=0.0, v_sprint_sub_knots=25.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(barrier, tracking, EffectorInput(effector_id="torpedo"))

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")
        self.assertTrue(eff.outcome.dwell_pass)
        self.assertAlmostEqual(eff.outcome.p_eff_nominal, 0.65, places=6)
        self.assertAlmostEqual(eff.outcome.expected_shots, 1.0 / eff.outcome.p_eff_effective, places=6)

        # Derived engagement band anchored at y_handoff with depth driven by v_evade [ASM-009, ASM-024]
        self.assertTrue(eff.engagement_band.active)
        self.assertAlmostEqual(eff.engagement_band.y_start_km, tracking.handoff_y_km, places=6)
        expected_depth = barrier.timeline.v_evade_km_s * (
            eff.engagement_band.t_neutralized_s - tracking.t_handoff_s
        )
        self.assertAlmostEqual(eff.engagement_band.band_depth_km, expected_depth, places=5)
        self.assertAlmostEqual(
            eff.engagement_band.y_end_km,
            eff.engagement_band.y_start_km + expected_depth,
            places=5,
        )

    def test_out_of_envelope_fails_cleanly(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="torpedo", delivery_offset_km=75.0),
        )
        self.assertFalse(eff.feasible)
        self.assertFalse(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "OUT_OF_ENVELOPE")
        self.assertFalse(eff.engagement_band.active)

    def test_depth_charge_dwell_time_pass_and_fail(self) -> None:
        barrier = evaluate_barrier(BarrierInput(v_sprint_sub_knots=25.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))

        # Default Depth Charge (R_engage=0.8 km, t_kill=1.0m): 2*0.8 km / 25 kt = 2.07m >= 1.0m -> PASS
        eff_ok = evaluate_effector(barrier, tracking, EffectorInput(effector_id="depth_charge"))
        self.assertTrue(eff_ok.feasible)
        self.assertTrue(eff_ok.outcome.engaged)
        self.assertTrue(eff_ok.outcome.dwell_pass)
        self.assertLess(eff_ok.outcome.aou_basket_factor, 1.0)
        self.assertIn("AOU_EXCEEDS_WEAPON_BASKET", [w.code for w in eff_ok.warnings])

        # Tight R_engage=0.4 km with t_kill=2.0m: sub sprints clear in 1.04m < 2.0m -> INSUFFICIENT_DWELL
        eff_short = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="depth_charge", r_engage_km=0.4, t_kill_min=2.0),
        )
        self.assertFalse(eff_short.feasible)
        self.assertFalse(eff_short.outcome.engaged)
        self.assertFalse(eff_short.outcome.dwell_pass)
        self.assertEqual(eff_short.outcome.status, "INSUFFICIENT_DWELL")

    def test_homing_torpedo_infeasible_if_slower_than_v_evade(self) -> None:
        barrier = evaluate_barrier(BarrierInput(v_quiet_knots=9.0, v_sprint_sub_knots=28.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="torpedo", v_weapon_knots=26.0),
        )
        self.assertFalse(eff.feasible)
        self.assertEqual(eff.outcome.status, "INFEASIBLE_SPEED")

    def test_loitering_munition_field_comms_taper_expended_and_even_respace(self) -> None:
        barrier = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0, heading_uncertainty_deg=20.0)
        )
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="loitering_munition", t_recover_min=10.0, r_comms_km=15.0),
        )

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")
        self.assertTrue(eff.loiter_comms_linked)
        self.assertGreater(len(eff.comms_links), 0)
        self.assertEqual(eff.platform_group_id, "effector_loiter_field")
        self.assertNotEqual(eff.platform_group_id, tracking.platform_group_id)

        # Tapered front-to-back counts [ASM-026]
        self.assertGreaterEqual(len(eff.loiter_tier_counts), 2)
        self.assertGreater(eff.loiter_tier_counts[0], eff.loiter_tier_counts[-1])

        # Unlinked R_comms=2.0 km reduces tapering and requires more total loitering units [ASM-030]
        eff_unlinked = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="loitering_munition", t_recover_min=10.0, r_comms_km=2.0),
        )
        self.assertFalse(eff_unlinked.loiter_comms_linked)
        self.assertGreater(eff_unlinked.loiter_total_assets, eff.loiter_total_assets)

        # Exact even re-spacing spacing math [ASM-021]
        self.assertIsNotNone(eff.loiter_initial_spacing_km)
        self.assertIsNotNone(eff.loiter_respaced_spacing_km)
        self.assertGreater(eff.loiter_respaced_spacing_km, eff.loiter_initial_spacing_km)

        # Triggered loitering unit becomes single-use EXPENDED
        triggered = [v for v in eff.vehicles if v.kind == "loitering_munition"]
        self.assertEqual(len(triggered), 1)
        t_neut = eff.engagement_band.t_neutralized_s
        after_trig = sample_vehicle_at_time(triggered[0], t_neut + 30.0)
        self.assertEqual(after_trig["state"], "EXPENDED")

        # Remaining peer units in engaged tier transition READY -> RECOVERING -> READY and shift inward!
        recovering_peers = [
            v for v in eff.vehicles if v.kind == "loitering_peer" and any(w.state == "RECOVERING" for w in v.waypoints)
        ]
        self.assertGreaterEqual(len(recovering_peers), 2)
        peer = recovering_peers[0]
        before_x = abs(sample_vehicle_at_time(peer, t_neut - 60.0)["x_km"])
        mid_state = sample_vehicle_at_time(peer, t_neut + 60.0)["state"]
        after_x = abs(sample_vehicle_at_time(peer, t_neut + 1200.0)["x_km"])
        self.assertEqual(mid_state, "RECOVERING")
        self.assertLess(after_x, before_x)

    def test_uuv_even_gap_respacing_in_stage1b_v2(self) -> None:
        barrier = evaluate_barrier(BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0))
        tr = evaluate_tracking(
            barrier, TrackingInput(archetype_id="uuv_relay_field", t_recover_min=10.0)
        )
        self.assertEqual(tr.platform_group_id, "tracker_uuv_field")
        self.assertIsNotNone(tr.uuv_initial_spacing_km)
        self.assertIsNotNone(tr.uuv_respaced_spacing_km)
        expected_respaced = compute_even_respace_spacing_km(120.0, tr.uuv_tier_counts[0])
        self.assertAlmostEqual(tr.uuv_respaced_spacing_km, expected_respaced, places=6)

        peers = [v for v in tr.vehicles if v.kind == "uuv_peer"]
        self.assertGreater(len(peers), 0)
        self.assertTrue(any(w.state == "RECOVERING" for w in peers[0].waypoints))

    def test_no_engagement_when_tracking_handoff_fails(self) -> None:
        gap_barrier = evaluate_barrier(BarrierInput(picket_spacing_km=40.0))
        tracking = evaluate_tracking(gap_barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(gap_barrier, tracking, EffectorInput(effector_id="torpedo"))
        self.assertFalse(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NO_TRACKING_HANDOFF")
        self.assertFalse(eff.engagement_band.active)


if __name__ == "__main__":
    unittest.main()
