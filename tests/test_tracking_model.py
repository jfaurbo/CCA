"""Unit tests for Stage 1b.v2 + Phase 1c.1 tracking feasibility, post-exit AOU, max-spacing, and R_comms."""

from __future__ import annotations

import unittest

from backend.assumptions import KNOTS_TO_KMH, TRACKER_ARCHETYPES, compute_sub_acoustic_multiplier
from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.tracking_model import (
    TrackingInput,
    compute_aou_radius_km,
    evaluate_tracking,
    sample_vehicle_at_time,
)


class TestStage1bTracking(unittest.TestCase):
    """Verify Phase 1c.1 continuous cavitation, post-exit AOU, max-spacing handoff, and R_comms."""

    def test_speed_toggle_quiet_vs_sprint_continuous_cavitation_curve(self) -> None:
        quiet_res = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        sprint_res = evaluate_barrier(BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0))
        expected_k = compute_sub_acoustic_multiplier(25.0)
        self.assertAlmostEqual(sprint_res.acoustic_multiplier, expected_k, places=6)
        self.assertAlmostEqual(sprint_res.r_eff_km, quiet_res.r_eff_km * expected_k, places=6)

        # Active dipping sonar stays at nominal active radius; best-mode USV benefits from cavitation boost
        helo_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="helicopter_dipping"))
        helo_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="helicopter_dipping"))
        self.assertAlmostEqual(helo_s.r_track_eff_km, helo_q.r_track_eff_km, places=6)

        usv_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="usv"))
        usv_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="usv"))
        self.assertAlmostEqual(usv_s.r_track_eff_km, usv_q.r_track_eff_km * expected_k, places=6)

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

    def test_post_exit_aou_and_max_spacing_handoff(self) -> None:
        barrier = evaluate_barrier(BarrierInput(corridor_width_km=160.0))
        tr = evaluate_tracking(barrier, TrackingInput(archetype_id="usv", standby_offset_km=18.0))

        # Core principle [ASM-028]: USV maximizes lateral spacing using post-exit re-acquisition window
        self.assertGreater(tr.launch_y_km, barrier.timeline.y_picket_km)
        self.assertGreater(tr.launch_x_km, 0.0)
        self.assertGreater(tr.t_arrive_s, tr.t_cue_s)
        self.assertTrue(tr.handoff_pass)
        self.assertGreater(tr.t_max_handoff_s, barrier.timeline.t_exp_s)
        self.assertLessEqual(tr.t_handoff_s, tr.t_max_handoff_s)
        self.assertLessEqual(tr.r_aou_at_handoff_km, tr.r_track_eff_km)
        self.assertGreater(tr.calculated_behind_stations, 0)
        self.assertNotIn("tracking_cost_usd", tr.to_dict())

        # Bounded inside [0, t_exp], linear growth ONLY after t_exp [ASM-011]
        v_km_s = (9.0 * KNOTS_TO_KMH) / 3600.0
        t_exp = barrier.timeline.t_exp_s
        self.assertAlmostEqual(compute_aou_radius_km(2.5, v_km_s, 0.0, t_exp), 2.5, places=6)
        self.assertAlmostEqual(compute_aou_radius_km(2.5, v_km_s, t_exp * 0.6, t_exp), 2.5, places=6)
        self.assertAlmostEqual(
            compute_aou_radius_km(2.5, v_km_s, t_exp + 600.0, t_exp),
            2.5 + v_km_s * 600.0,
            places=6,
        )

        # Push standby far back so USV cannot reach even before t_max_handoff => FAIL_LATE_ARRIVAL
        tr_late = evaluate_tracking(barrier, TrackingInput(archetype_id="usv", standby_offset_km=180.0))
        self.assertFalse(tr_late.handoff_pass)
        self.assertEqual(tr_late.handoff_status, "FAIL_LATE_ARRIVAL")

    def test_helo_two_ship_leapfrog_max_two_rings_active(self) -> None:
        barrier = evaluate_barrier(BarrierInput(transit_depth_km=100.0, sub_exit_heading_deg=15.0))
        tr = evaluate_tracking(barrier, TrackingInput(archetype_id="helicopter_dipping"))
        self.assertTrue(tr.handoff_pass)
        self.assertEqual(len(tr.vehicles), 2)
        self.assertEqual([v.id for v in tr.vehicles], ["HELO-A", "HELO-B"])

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

    def test_uuv_acoustic_comms_linked_vs_unlinked_heading_uncertainty(self) -> None:
        barrier = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, transit_depth_km=95.0, heading_uncertainty_deg=20.0)
        )
        # Linked underwater acoustic comms (R_comms=15 km >= dy_cell ~7.2 km) [ASM-030]
        tr_linked = evaluate_tracking(
            barrier,
            TrackingInput(archetype_id="uuv_relay_field", v_sprint_knots=4.0, r_track_km=5.0, r_comms_km=15.0),
        )
        self.assertTrue(tr_linked.feasible)
        self.assertTrue(tr_linked.handoff_pass)
        self.assertTrue(tr_linked.uuv_comms_linked)
        self.assertGreater(len(tr_linked.comms_links), 0)
        # Full trajectory-aware tapering: strictly fewer UUVs toward back
        self.assertGreater(tr_linked.uuv_tier_counts[0], tr_linked.uuv_tier_counts[-1])

        # Unlinked underwater comms (R_comms=3 km < dy_cell): must surface & taper capped by ±20°!
        tr_unlinked = evaluate_tracking(
            barrier,
            TrackingInput(archetype_id="uuv_relay_field", v_sprint_knots=4.0, r_track_km=5.0, r_comms_km=3.0),
        )
        self.assertFalse(tr_unlinked.uuv_comms_linked)
        self.assertEqual(len(tr_unlinked.comms_links), 0)
        self.assertGreater(tr_unlinked.calculated_total_assets, tr_linked.calculated_total_assets)
        self.assertIn("UUV_COMMS_UNLINKED", [w.code for w in tr_unlinked.warnings])

        # Unlinked tier 1 UUV must pop up for COMM_SURFACE
        uuv_t1_unlinked = tr_unlinked.vehicles[0]
        states = [w.state for w in uuv_t1_unlinked.waypoints]
        self.assertIn("ENGAGED", states)
        self.assertIn("COMM_SURFACE", states)
        self.assertIn("DISENGAGED", states)

    def test_mpa_stage2_ladder_track_note(self) -> None:
        barrier = evaluate_barrier(BarrierInput())
        tr_mpa = evaluate_tracking(barrier, TrackingInput(archetype_id="aircraft_sonobuoy"))
        self.assertIsNotNone(tr_mpa.stage2_note)
        self.assertIn("ASM-020", tr_mpa.stage2_note)


if __name__ == "__main__":
    unittest.main()
