"""Unit tests for Phase 1c.2 agnostic tracking: pre-acquisition search bubbles,
2D overlap + t_acquire, strict leading geometry (no tail-chase), optimal loiter AOOs,
two-unit pincer response, and Sub-Surface Slow/Fast."""

from __future__ import annotations

import math
import unittest

from backend.assumptions import KNOTS_TO_KMH, TRACKER_ARCHETYPES, compute_sub_acoustic_multiplier
from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.tracking_model import (
    TrackingInput,
    compute_aou_radius_km,
    evaluate_tracking,
    sample_vehicle_at_time,
    solve_circle_entry_exit_s,
)


class TestPhase1c2Tracking(unittest.TestCase):
    """Verify agnostic trackers, pre-contact search bubbles, t_acquire, leading pincer, and R_comms."""

    def test_agnostic_taxonomy_and_legacy_id_aliases(self) -> None:
        expected_ids = {
            "fixed_wing",
            "rotary_wing",
            "surface",
            "crewed_surface",
            "sub_surface_slow",
            "sub_surface_fast",
            "rocket",
        }
        self.assertEqual(set(TRACKER_ARCHETYPES.keys()), expected_ids)

        barrier = evaluate_barrier(BarrierInput())
        legacy_usv = evaluate_tracking(barrier, TrackingInput(archetype_id="usv"))
        agnostic_surf = evaluate_tracking(barrier, TrackingInput(archetype_id="surface"))
        self.assertEqual(legacy_usv.archetype_id, "surface")
        self.assertAlmostEqual(legacy_usv.t_handoff_s, agnostic_surf.t_handoff_s, places=6)

    def test_pre_acquisition_search_bubbles_and_angle_agnostic_overlap_acquire(self) -> None:
        barrier = evaluate_barrier(BarrierInput(sub_exit_heading_deg=-15.0, heading_uncertainty_deg=15.0))
        tr = evaluate_tracking(barrier, TrackingInput(archetype_id="surface", t_acquire_min=2.5))
        self.assertTrue(tr.handoff_pass)

        # Primary responder must show its sonar search bubble BEFORE acquiring the threat [ASM-031]
        primary = tr.vehicles[0]
        pre_sample = sample_vehicle_at_time(primary, tr.t_cue_s - 30.0)
        self.assertTrue(pre_sample["bubble_active"])
        self.assertEqual(pre_sample["state"], "SEARCHING")

        transit_sample = sample_vehicle_at_time(primary, 0.5 * (tr.t_cue_s + tr.t_contact_s))
        self.assertTrue(transit_sample["bubble_active"])
        self.assertEqual(transit_sample["state"], "TRANSITING")

        # Once search bubble overlaps threat, ACQUIRING runs for exact t_acquire_min (2.5m = 150s)
        self.assertAlmostEqual(tr.t_handoff_s - tr.t_contact_s, 150.0, places=5)
        acq_sample = sample_vehicle_at_time(primary, tr.t_contact_s + 45.0)
        self.assertTrue(acq_sample["bubble_active"])
        self.assertEqual(acq_sample["state"], "ACQUIRING")

        # Verify angle-agnostic 2D circle overlap helper on angled post-exit heading
        t_in, t_out = solve_circle_entry_exit_s(
            center_x_km=tr.contact_x_km,
            center_y_km=tr.contact_y_km,
            radius_km=5.0,
            barrier=barrier,
        )
        self.assertIsNotNone(t_in)
        self.assertIsNotNone(t_out)
        self.assertAlmostEqual((t_out - t_in) * barrier.timeline.v_km_s, 10.0, places=2)

    def test_strict_leading_no_tail_chase_and_two_unit_pincer(self) -> None:
        barrier_angled = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, heading_uncertainty_deg=18.0, sub_exit_heading_deg=-16.0)
        )
        tr_pincer = evaluate_tracking(barrier_angled, TrackingInput(archetype_id="surface"))
        self.assertTrue(tr_pincer.handoff_pass)
        self.assertEqual(tr_pincer.responders_dispatched, 2)
        self.assertGreater(tr_pincer.pickets_per_station, 0.0)
        self.assertEqual(len(tr_pincer.field_nodes), 2)  # LOITER-AOO-L and LOITER-AOO-R

        # Responder loiters South (down-track) and moves forward/inward to stay IN FRONT OF submarine (never chasing)
        primary = tr_pincer.vehicles[0]
        w_start = primary.waypoints[0]
        s_lock = sample_vehicle_at_time(primary, tr_pincer.t_handoff_s)
        self.assertGreaterEqual(w_start.y_km, tr_pincer.contact_y_km)
        self.assertGreater(s_lock["y_km"], tr_pincer.handoff_y_km)  # Pacing ahead of sub!

        # Placing loiter station behind submarine at cue time fails cleanly (tail-chase prohibited [ASM-032])
        tr_behind = evaluate_tracking(
            barrier_angled, TrackingInput(archetype_id="surface", standby_offset_km=0.0, t_cue_min=15.0)
        )
        self.assertFalse(tr_behind.handoff_pass)
        self.assertEqual(tr_behind.handoff_status, "FAIL_CANNOT_LEAD")

    def test_dynamic_feasibility_greying_and_sub_surface_slow_vs_fast(self) -> None:
        quiet_barrier = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        tr_q = evaluate_tracking(quiet_barrier, TrackingInput(archetype_id="surface"))
        for aid in TRACKER_ARCHETYPES:
            self.assertTrue(tr_q.archetype_feasibility[aid].feasible)

        # Sub-Surface Fast covers far wider station spacing than Sub-Surface Slow field
        tr_sub_slow = evaluate_tracking(quiet_barrier, TrackingInput(archetype_id="sub_surface_slow"))
        tr_sub_fast = evaluate_tracking(quiet_barrier, TrackingInput(archetype_id="sub_surface_fast"))
        self.assertTrue(tr_sub_slow.handoff_pass)
        self.assertTrue(tr_sub_fast.handoff_pass)
        self.assertGreater(tr_sub_fast.station_spacing_km, tr_sub_slow.station_spacing_km)

        sprint_barrier = evaluate_barrier(BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0))
        tr_s = evaluate_tracking(sprint_barrier, TrackingInput(archetype_id="fixed_wing"))
        self.assertFalse(tr_s.archetype_feasibility["surface"].feasible)
        self.assertFalse(tr_s.archetype_feasibility["crewed_surface"].feasible)
        self.assertFalse(tr_s.archetype_feasibility["sub_surface_fast"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["fixed_wing"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["rotary_wing"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["sub_surface_slow"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["rocket"].feasible)

    def test_rotary_wing_leapfrog_and_sub_surface_slow_comms(self) -> None:
        barrier = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0, heading_uncertainty_deg=20.0)
        )
        helo = evaluate_tracking(barrier, TrackingInput(archetype_id="rotary_wing"))
        self.assertTrue(helo.handoff_pass)
        rot_pair = [v for v in helo.vehicles if v.id in ("ROT-A", "ROT-B")]
        self.assertEqual(len(rot_pair), 2)

        # Sub-Surface (Slow) linked vs unlinked R_comms [ASM-030]
        tr_linked = evaluate_tracking(
            barrier, TrackingInput(archetype_id="sub_surface_slow", r_comms_km=15.0)
        )
        tr_unlinked = evaluate_tracking(
            barrier, TrackingInput(archetype_id="sub_surface_slow", r_comms_km=3.0)
        )
        self.assertTrue(tr_linked.uuv_comms_linked)
        self.assertFalse(tr_unlinked.uuv_comms_linked)
        self.assertGreater(tr_unlinked.calculated_total_assets, tr_linked.calculated_total_assets)

        # Post-exit AOU bounded inside [0, t_exp] and linear after t_exp [ASM-011]
        v_km_s = (9.0 * KNOTS_TO_KMH) / 3600.0
        t_exp = barrier.timeline.t_exp_s
        self.assertAlmostEqual(compute_aou_radius_km(2.5, v_km_s, 0.5 * t_exp, t_exp), 2.5, places=6)
        self.assertAlmostEqual(
            compute_aou_radius_km(2.5, v_km_s, t_exp + 600.0, t_exp), 2.5 + v_km_s * 600.0, places=6
        )

    def test_continuous_cavitation_scaling(self) -> None:
        quiet_res = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        sprint_res = evaluate_barrier(BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0))
        expected_k = compute_sub_acoustic_multiplier(25.0)
        self.assertAlmostEqual(sprint_res.acoustic_multiplier, expected_k, places=6)
        self.assertAlmostEqual(sprint_res.r_eff_km, quiet_res.r_eff_km * expected_k, places=6)


if __name__ == "__main__":
    unittest.main()
