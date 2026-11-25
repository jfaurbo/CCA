"""Unit tests for Stage 1b behind-picket tracking distribution, feasibility, AOU, and handoff."""

from __future__ import annotations

import math
import unittest

from backend.assumptions import KNOTS_TO_KMH, TRACKER_ARCHETYPES
from backend.barrier_model import BarrierInput, evaluate_barrier
from backend.tracking_model import (
    TrackingInput,
    compute_aou_radius_km,
    evaluate_tracking,
    tracking_state_at_time,
)


class TestStage1bTracking(unittest.TestCase):
    """Verify Stage 1b physics, speed toggle, feasibility greying, UUV field, and handoff."""

    def test_speed_toggle_quiet_vs_sprint_acoustic_multiplier(self) -> None:
        quiet_res = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        sprint_res = evaluate_barrier(
            BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0, k_acoustic_sprint=1.65)
        )

        self.assertEqual(quiet_res.v_sub_knots, 9.0)
        self.assertEqual(sprint_res.v_sub_knots, 25.0)
        self.assertAlmostEqual(sprint_res.r_nom_km, quiet_res.r_nom_km * 1.65, places=6)
        self.assertAlmostEqual(sprint_res.r_eff_km, quiet_res.r_eff_km * 1.65, places=6)

        # Active dipping sonar bubble stays speed-invariant (1.0x), while passive USV grows 1.65x [ASM-009]
        helo_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="helicopter_dipping"))
        helo_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="helicopter_dipping"))
        self.assertAlmostEqual(helo_s.r_track_eff_km, helo_q.r_track_eff_km, places=6)

        usv_q = evaluate_tracking(quiet_res, TrackingInput(archetype_id="usv"))
        usv_s = evaluate_tracking(sprint_res, TrackingInput(archetype_id="usv"))
        self.assertAlmostEqual(usv_s.r_track_eff_km, usv_q.r_track_eff_km * 1.65, places=6)

    def test_dynamic_feasibility_greying_at_sprint_speed(self) -> None:
        # At Quiet (9 kt), all 6 default archetypes should be feasible
        quiet_barrier = evaluate_barrier(BarrierInput(sub_speed_mode="quiet", v_quiet_knots=9.0))
        tr_q = evaluate_tracking(quiet_barrier, TrackingInput(archetype_id="usv"))
        for aid in TRACKER_ARCHETYPES:
            self.assertTrue(
                tr_q.archetype_feasibility[aid].feasible,
                f"Expected {aid} feasible at 9 kt",
            )

        # At Sprint/Dash (25 kt), slow mobile pacers (USV v_track=14, Crewed/SSK v_track=12) must be infeasible
        sprint_barrier = evaluate_barrier(
            BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0)
        )
        tr_s = evaluate_tracking(sprint_barrier, TrackingInput(archetype_id="aircraft_sonobuoy"))
        self.assertFalse(tr_s.archetype_feasibility["usv"].feasible)
        self.assertIn("25.0 kt", tr_s.archetype_feasibility["usv"].reason)
        self.assertFalse(tr_s.archetype_feasibility["crewed_surface_ssk"].feasible)

        # Fast Aircraft, Helo (2 stations), UUV Relay Field, and Rocket remain feasible at 25 kt
        self.assertTrue(tr_s.archetype_feasibility["aircraft_sonobuoy"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["helicopter_dipping"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["uuv_relay_field"].feasible)
        self.assertTrue(tr_s.archetype_feasibility["rocket_sensor"].feasible)

        # Raising USV v_track slider to 28 kt + v_sprint to 35 kt (future tech progression) unlocks feasibility
        tr_usv_future = evaluate_tracking(
            sprint_barrier,
            TrackingInput(archetype_id="usv", v_sprint_knots=35.0, v_track_knots=28.0),
        )
        self.assertTrue(tr_usv_future.feasible)

    def test_uuv_relay_field_density_and_comm_surface_lifecycle(self) -> None:
        barrier = evaluate_barrier(
            BarrierInput(corridor_width_km=120.0, transit_depth_km=80.0, min_downstream_depth_km=35.0)
        )
        tr = evaluate_tracking(
            barrier,
            TrackingInput(archetype_id="uuv_relay_field", d_prosecute_km=35.0, r_track_km=5.0),
        )
        self.assertTrue(tr.feasible)
        self.assertTrue(tr.handoff_pass)
        self.assertEqual(tr.handoff_status, "PASS")

        # Expected grid: step_max = 1.5 * 5 = 7.5 km => cols = ceil(120/7.5)=16, rows = ceil(35/7.5)=5 => 80 UUVs
        self.assertEqual(tr.lateral_columns, 16)
        self.assertEqual(tr.relay_tiers, 5)
        self.assertEqual(tr.total_tracking_assets, 80)
        self.assertGreater(tr.field_density_per_1000km2, 0.0)
        self.assertEqual(len(tr.relay_events), 5)

        # Verify first UUV transitions from TRACKING_RELAY to COMM_SURFACE after submarine exits its bubble
        first_leg = tr.relay_events[0]
        self.assertIsNotNone(first_leg.t_surface_end_s)
        mid_leg_t = 0.5 * (first_leg.t_acquire_s + first_leg.t_release_s)
        state_track = tracking_state_at_time(barrier, tr, mid_leg_t)
        self.assertIn(first_leg.asset_id, state_track["active_uuv_ids"])

        after_leg_t = first_leg.t_release_s + 60.0
        state_surf = tracking_state_at_time(barrier, tr, after_leg_t)
        self.assertIn(first_leg.asset_id, state_surf["surfacing_uuv_ids"])

    def test_aou_growth_and_handoff_pass_vs_fail(self) -> None:
        barrier = evaluate_barrier(BarrierInput(min_downstream_depth_km=35.0))
        v_km_s = (9.0 * KNOTS_TO_KMH) / 3600.0

        # Exact linear AOU formula r_AOU(t) = r_0 + v_sub * t [ASM-011]
        self.assertEqual(compute_aou_radius_km(2.5, v_km_s, -10.0), 0.0)
        self.assertAlmostEqual(compute_aou_radius_km(2.5, v_km_s, 600.0), 2.5 + v_km_s * 600.0, places=6)

        # Default USV stationed 10 km behind picket intercepts well before t_exp (~65 min) => PASS
        tr_pass = evaluate_tracking(barrier, TrackingInput(archetype_id="usv", standby_offset_km=10.0))
        self.assertTrue(tr_pass.handoff_pass)
        self.assertEqual(tr_pass.handoff_status, "PASS")
        self.assertGreater(tr_pass.handoff_margin_s, 0.0)

        # Push USV standby offset far back (150 km) so arrival exceeds t_exp => FAIL_LATE_ARRIVAL
        tr_late = evaluate_tracking(
            barrier, TrackingInput(archetype_id="usv", standby_offset_km=150.0)
        )
        self.assertFalse(tr_late.handoff_pass)
        self.assertEqual(tr_late.handoff_status, "FAIL_LATE_ARRIVAL")
        self.assertLess(tr_late.handoff_margin_s, 0.0)

        # Coverage gap barrier => FAIL_NO_BARRIER_CUE
        gap_barrier = evaluate_barrier(BarrierInput(corridor_width_km=240.0, node_count=4))
        tr_gap = evaluate_tracking(gap_barrier, TrackingInput(archetype_id="aircraft_sonobuoy"))
        self.assertFalse(tr_gap.handoff_pass)
        self.assertEqual(tr_gap.handoff_status, "FAIL_NO_BARRIER_CUE")

    def test_rocket_sensor_tagged_speculative_and_fast_arrival(self) -> None:
        sprint_barrier = evaluate_barrier(
            BarrierInput(sub_speed_mode="sprint", v_sprint_sub_knots=25.0, min_downstream_depth_km=40.0)
        )
        tr_rkt = evaluate_tracking(
            sprint_barrier,
            TrackingInput(archetype_id="rocket_sensor", d_prosecute_km=40.0),
        )
        self.assertTrue(tr_rkt.speculative)
        self.assertEqual(tr_rkt.assumption_id, "ASM-015")
        self.assertTrue(tr_rkt.feasible)
        self.assertTrue(tr_rkt.handoff_pass)
        self.assertIn("SPECULATIVE_HIGH_COST", [w.code for w in tr_rkt.warnings])
        self.assertGreater(tr_rkt.expendable_rounds_or_buoys, 0)


if __name__ == "__main__":
    unittest.main()
