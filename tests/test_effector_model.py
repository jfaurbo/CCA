"""Unit tests for Phase 1c deterministic effectors, derived engagement band, and loitering field re-spacing."""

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
    """Verify derived engagement band, deterministic playback + stochastic hooks, and loitering field."""

    def test_torpedo_derived_engagement_band_and_deterministic_neutralization(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(barrier, tracking, EffectorInput(effector_id="torpedo"))

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")
        self.assertEqual(eff.outcome.stochastic_mode, "deterministic")
        self.assertAlmostEqual(eff.outcome.p_eff_nominal, 0.65, places=6)
        self.assertAlmostEqual(eff.outcome.expected_shots, 1.0 / eff.outcome.p_eff_effective, places=6)
        self.assertGreaterEqual(eff.outcome.shots_for_90pct, 1)

        # Derived engagement band must anchor exactly at tracking handoff y_handoff [ASM-024]
        self.assertTrue(eff.engagement_band.active)
        self.assertAlmostEqual(eff.engagement_band.y_start_km, tracking.handoff_y_km, places=6)
        expected_depth = barrier.timeline.v_km_s * (
            eff.engagement_band.t_neutralized_s - tracking.t_handoff_s
        )
        self.assertAlmostEqual(eff.engagement_band.band_depth_km, expected_depth, places=6)
        self.assertAlmostEqual(
            eff.engagement_band.y_end_km,
            eff.engagement_band.y_start_km + expected_depth,
            places=6,
        )

    def test_out_of_envelope_fails_cleanly(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        # Push torpedo delivery origin 70 km behind picket (> R_launch 8 + R_reach 15 = 23 km)
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="torpedo", delivery_offset_km=70.0),
        )
        self.assertFalse(eff.feasible)
        self.assertFalse(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "OUT_OF_ENVELOPE")
        self.assertFalse(eff.engagement_band.active)

    def test_depth_charge_aou_basket_derating(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        # Depth charge has tight R_reach=2.0 km while USV handoff AOU is ~13.9 km -> derates P_eff
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="depth_charge", delivery_offset_km=5.0, r_launch_km=12.0, r_reach_km=2.0),
        )
        self.assertTrue(eff.outcome.engaged)
        self.assertLess(eff.outcome.aou_basket_factor, 1.0)
        self.assertLess(eff.outcome.p_eff_effective, eff.outcome.p_eff_nominal)
        self.assertIn("AOU_EXCEEDS_WEAPON_BASKET", [w.code for w in eff.warnings])

    def test_loitering_munition_field_taper_expended_and_even_respace(self) -> None:
        barrier = evaluate_barrier(BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0))
        tracking = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        eff = evaluate_effector(
            barrier,
            tracking,
            EffectorInput(effector_id="loitering_munition", t_recover_min=10.0),
        )

        self.assertTrue(eff.feasible)
        self.assertTrue(eff.outcome.engaged)
        self.assertEqual(eff.outcome.status, "NEUTRALIZED")
        self.assertEqual(eff.platform_group_id, "effector_loiter_field")
        self.assertNotEqual(eff.platform_group_id, tracking.platform_group_id)

        # Tapered front-to-back counts [ASM-026]
        self.assertGreaterEqual(len(eff.loiter_tier_counts), 2)
        self.assertGreater(eff.loiter_tier_counts[0], eff.loiter_tier_counts[-1])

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
