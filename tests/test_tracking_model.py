"""Unit tests for Stage 1b tracking feasibility, 2-helo leapfrog, tapered UUV field, and honest handoff."""

from __future__ import annotations

import unittest

from backend.assumptions import KNOTS_TO_KMH, TRACKER_ARCHETYPES
from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.tracking_model import (
    TrackingInput,
    compute_aou_radius_km,
    evaluate_tracking,
    sample_vehicle_at_time,
)


class TestStage1bTracking(unittest.TestCase):
    """Verify Stage 1b physics, honest standby intercept, 2-helo leapfrog, and tapered UUV field."""

    def test_speed_toggle_quiet_vs_sprint_acoustic_multiplier(self) -> None:
        quiet_res = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        sprint_res = evaluate_barrier(
            BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0, k_acoustic_sprint=1.65)
        )
        self.assertAlmostEqual(sprint_res.r_eff_km, quiet_res.r_eff_km * 1.65, places=6)

        helo_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="helicopter_dipping"))
        helo_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="helicopter_dipping"))
        self.assertAlmostEqual(helo_s.r_track_eff_km, helo_q.r_track_eff_km, places=6)

        usv_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="usv"))
        usv_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="usv"))
        self.assertAlmostEqual(usv_s.r_track_eff_km, usv_q.r_track_eff_km * 1.65, places=6)

    def test_dynamic_feasibility_greying_at_sprint_speed(self) -> None:
        quiet_barrier = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        tr_q = evaluate_tracking(quiet_barrier, TrackingInput(archetype_id="usv"))
        for aid in TRACKER_ARCHETYPES:
            self.assertTrue(tr_q.archetype_feasibility[aid].feasible)

        sprint_barrier = evaluate_barrier(BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0))
        tr_s = evaluate_tracking(sprint_barrier, TrackingInput(archetype_id="aircraft_sonobuoy"))
        self.assertFalse(tr_s.archetype_feasibility["usv"].feasible)
        self.assertFalse(tr_s.archetype_feasibility["crewed_surface_ssk"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["aircraft_sonobuoy"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["helicopter_dipping"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["uuv_relay_field"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["rocket_sensor"].feasible)

        # Future tech slider override unlocks USV feasibility at 25 kt
        tr_usv_future = evaluate_tracking(
            sprint_barrier,
            TrackingInput(archetype_id="usv", v_sprint_knots=35.0, v_track_knots=28.0),
        )
        self.assertTrue(tr_usv_future.feasible)

    def test_honest_standby_launch_and_calculated_behind_count(self) -> None:
        barrier = evaluate_barrier(BarrierInput(corridor_width_km=160.0))
        tr = evaluate_tracking(barrier, TrackingInput(archetype_id="usv", standby_offset_km=18.0))

        # Must launch honestly from behind-picket standby (NOT at t_exp or x=0!)
        self.assertGreater(tr.launch_y_km, barrier.timeline.y_picket_km)
        self.assertGreater(tr.launch_x_km, 0.0)
        self.assertGreater(tr.t_arrive_s, tr.t_cue_s)
        self.assertTrue(tr.handoff_pass)
        self.assertLessEqual(tr.t_handoff_s, barrier.timeline.t_exp_s)
        self.assertGreater(tr.calculated_behind_stations, 0)
        # Cost intentionally excluded [ASM-016]
        self.assertNotIn("tracking_cost_usd", tr.to_dict())

        # Push standby far back so USV cannot reach before t_exp => FAIL_LATE_ARRIVAL
        tr_late = evaluate_tracking(barrier, TrackingInput(archetype_id="usv", standby_offset_km=120.0))
        self.assertFalse(tr_late.handoff_pass)
        self.assertEqual(tr_late.handoff_status, "FAIL_LATE_ARRIVAL")

    def test_helo_two_ship_leapfrog_max_two_rings_active(self) -> None:
        barrier = evaluate_barrier(BarrierInput(transit_depth_km=100.0))
        tr = evaluate_tracking(barrier, TrackingInput(archetype_id="helicopter_dipping"))
        self.assertTrue(tr.handoff_pass)
        self.assertEqual(len(tr.vehicles), 2)
        self.assertEqual([v.id for v in tr.vehicles], ["HELO-A", "HELO-B"])

        # Sweep entire timeline: never more than 2 dipping rings active simultaneously!
        t_start = barrier.timeline.t_start_s
        t_end = barrier.timeline.t_end_s
        max_active_rings = 0
        saw_single_ring = False
        saw_helo_a_dip = False
        saw_helo_b_dip = False

        steps = 200
        for i in range(steps + 1):
            t = t_start + (t_end - t_start) * (i / steps)
            s_a = sample_vehicle_at_time(tr.vehicles[0], t)
            s_b = sample_vehicle_at_time(tr.vehicles[1], t)
            active = int(s_a["bubble_active"]) + int(s_b["bubble_active"])
            max_active_rings = max(max_active_rings, active)
            if active == 1:
                saw_single_ring = True
            if s_a["state"] == "DIPPING":
                saw_helo_a_dip = True
            if s_b["state"] == "DIPPING":
                saw_helo_b_dip = True

        self.assertLessEqual(max_active_rings, 2)
        self.assertTrue(saw_single_ring)
        self.assertTrue(saw_helo_a_dip)
        self.assertTrue(saw_helo_b_dip)

    def test_uuv_trajectory_aware_tapered_field_and_comm_surface(self) -> None:
        barrier = evaluate_barrier(BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0))
        tr = evaluate_tracking(
            barrier,
            TrackingInput(archetype_id="uuv_relay_field", v_sprint_knots=4.0, r_track_km=5.0),
        )
        self.assertTrue(tr.feasible)
        self.assertTrue(tr.handoff_pass)
        self.assertGreaterEqual(len(tr.uuv_tier_counts), 3)
        # Trajectory-aware tapering: strictly fewer UUVs required toward the back [ASM-018]
        self.assertGreater(tr.uuv_tier_counts[0], tr.uuv_tier_counts[-1])
        for i in range(len(tr.uuv_tier_counts) - 1):
            self.assertGreaterEqual(tr.uuv_tier_counts[i], tr.uuv_tier_counts[i + 1])

        # Verify tier 1 UUV transitions ENGAGED -> COMM_SURFACE -> DISENGAGED
        uuv_t1 = tr.vehicles[0]
        states = [w.state for w in uuv_t1.waypoints]
        self.assertIn("ENGAGED", states)
        self.assertIn("COMM_SURFACE", states)
        self.assertIn("DISENGAGED", states)

    def test_mpa_stage2_ladder_track_note_and_aou_formula(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tr_mpa = evaluate_tracking(barrier, TrackingInput(archetype_id="aircraft_sonobuoy"))
        self.assertIsNotNone(tr_mpa.stage2_note)
        self.assertIn("ASM-020", tr_mpa.stage2_note)

        v_km_s = (9.0 * KNOTS_TO_KMH) / 3600.0
        self.assertAlmostEqual(compute_aou_radius_km(2.5, v_km_s, 600.0), 2.5 + v_km_s * 600.0, places=6)


if __name__ == "__main__":
    unittest.main()
