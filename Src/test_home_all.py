import os
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from achsprofil import load_profile, profile_path, validate_profile
from home_all import HOME_AXES, home_all_arguments, teach_references
from inform_job import JobMove, JobOutput, append_cube_waypoint, delete_job_step, insert_job_output, load_job
from manuell import job_fault_text, motion_arguments
from manuell_link import ManualLink, parse_snapshot


ROOT = Path(__file__).resolve().parent.parent


class HomeAllTests(unittest.TestCase):
    def test_job_reports_actual_axis_and_endstop(self):
        profile = load_profile(profile_path())
        slot = motion_arguments("A4", profile["A4"], home=True, direction=1)[0]
        snapshot = parse_snapshot(
            f"RC2_VIEW/A 0 0 0 JOB_ABBRUCH 111011111 010 2 42 ENDSCHALTER:{slot}:-4\n".encode("ascii"), 0,
        )
        self.assertEqual(job_fault_text(snapshot.job_status, profile), "A4 · Endschalter D15 LOW war aktiv.")

    def test_cube1_job_is_executable(self):
        job = load_job(ROOT / "Jobs" / "Cube1.JBI")

        self.assertEqual(job.name, "Cube1")
        self.assertTrue(job.home_all)

    def test_other_job_instructions_are_not_executable(self):
        source = (ROOT / "Jobs" / "Cube1.JBI").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Cube1.JBI"
            path.write_text(source.replace("RC2_HOME ALL", "RC2_HOME A1"), encoding="utf-8")

            self.assertFalse(load_job(path).home_all)

    def test_home_payload_covers_four_configured_axes(self):
        profile = load_profile(ROOT / "Axis" / "achsen.json")
        arguments = home_all_arguments(profile)
        axes = [arguments[offset:offset + 12] for offset in range(0, len(arguments), 12)]

        self.assertEqual(len(axes), 4)
        self.assertEqual([axis[0] for axis in axes], [
            motion_arguments(axis, profile[axis], home=True, direction=1)[0] for axis in HOME_AXES
        ])
        self.assertTrue(all(axis[5] != 0 and axis[9] == -1 for axis in axes))
        self.assertTrue(all(axis[3] == max(1, axis[2] // 5) for axis in axes))

    def test_project_profile_ignores_local_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory) / "RC2_4A" / "achsen.json"
            local.parent.mkdir()
            local.write_text("not a profile")
            with patch.dict(os.environ, {"LOCALAPPDATA": directory}):
                self.assertEqual(profile_path(), ROOT / "Axis" / "achsen.json")
                profile = load_profile(profile_path())

        self.assertEqual(profile["A3"]["steckplatz"], "E1")

    def test_legacy_profile_uses_previous_jog_rate_for_production(self):
        source = load_profile(profile_path())
        for values in source.values():
            del values["production_rate"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "achsen.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            loaded = load_profile(path)
            self.assertTrue(all(values["production_rate"] == values["jog_rate"] for values in loaded.values()))

    def test_job_rates_use_production_percent_and_home_uses_jog_rate(self):
        profile = load_profile(profile_path())
        for axis in HOME_AXES:
            profile[axis].update(jog_rate="400", production_rate="1600")
        home = home_all_arguments(profile)
        teach = home_all_arguments(profile, (0, 0, 0, 0))
        full = home_all_arguments(profile, (0, 0, 0, 0), production_percent=Decimal(100))
        scaled = home_all_arguments(profile, (0, 0, 0, 0), production_percent=Decimal("12.5"))
        self.assertEqual(home[2::12], (400,) * 4)
        self.assertEqual(teach[2::15], (400,) * 4)
        self.assertEqual(full[2::15], (1600,) * 4)
        self.assertEqual(scaled[2::15], (200,) * 4)

    def test_production_rate_has_separate_limit_above_16_bits(self):
        profile = load_profile(profile_path())
        profile["A1"].update(jog_rate="10000", production_rate="800000")
        validate_profile(profile)
        target = home_all_arguments(profile, (0, 0, 0, 0), production_percent=Decimal(100))
        self.assertEqual(target[15 * HOME_AXES.index("A1") + 2], 800000)
        for field, value in (("jog_rate", "10001"), ("production_rate", "800001")):
            with self.subTest(field=field):
                previous = profile["A1"][field]
                profile["A1"][field] = value
                with self.assertRaises(ValueError):
                    validate_profile(profile)
                profile["A1"][field] = previous

    def test_job_status_snapshot_during_motion(self):
        snapshot = parse_snapshot(
            b"RC2_VIEW/A 0 0 0 FAEHRT 000000000 000 2 42 HOME_A1_A3",
            0,
        )

        if snapshot is None:
            self.fail("Running job snapshot did not parse")
        self.assertTrue(snapshot.supports_jobs)
        self.assertEqual((snapshot.job_id, snapshot.job_status), (42, "HOME_A1_A3"))
        self.assertIsNone(snapshot.pose)

    def test_job_status_snapshot_after_completion(self):
        snapshot = parse_snapshot(
            b"RC2_VIEW/A 0 0 0 REFERENZ_OK 000000000 000 2 42 DONE 1 11 2 22 3 33 4 44 5 55 "
            b"12000 2500 2510 2520 2530 2540",
            0,
        )

        if snapshot is None or snapshot.measurements is None:
            self.fail("Completed job snapshot with measurements did not parse")
        self.assertEqual((snapshot.job_id, snapshot.job_status), (42, "DONE"))
        self.assertEqual(snapshot.measurements.voltage_mv, 12000)
        self.assertEqual(snapshot.pose[3], (4, 44))

    def test_position_rates_are_separate_from_pose_and_measurements(self):
        response = (b"RC2_VIEW/B 0 0 0 POSITION_OK 000000000 000 2 42 DONE 1 11 2 22 3 33 4 44 5 55 "
                    b"12000 2500 2510 2520 2530 2540 4000 0 1950 9320 12000")
        snapshot = parse_snapshot(response, 0)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.position_rates, (4000, 0, 1950, 9320, 12000))
        self.assertEqual(snapshot.pose[3], (4, 44))
        self.assertEqual(snapshot.measurements.voltage_mv, 12000)
        self.assertIsNone(parse_snapshot(response.replace(b"DONE", b"POSITION"), 0))

    def test_link_sends_batch_home_command(self):
        link = ManualLink()
        arguments = home_all_arguments(load_profile(ROOT / "Axis" / "achsen.json"))
        command_id = link.start_job(arguments)
        _, payload, request_id = link.take()

        self.assertEqual(request_id, command_id)
        self.assertTrue(payload.startswith(f"RC2_HOMESTAGED {command_id} ".encode("ascii")))
        self.assertLess(len(payload), 512)
        self.assertEqual(link.take()[1], f"RC2_KEEP {command_id}\n".encode("ascii"))
        link.stop()
        self.assertEqual(link.take()[1], b"RC2_STOP\n")

    def test_path_view_preserves_pose_and_reports_buffer_progress(self):
        prefix = b"RC2_VIEW/C 0 0 0 POSITION_OK 000000000 000 2 42 "
        active = parse_snapshot(prefix + b"POSITION 3", 0)
        self.assertTrue(active.supports_linear_path)
        self.assertEqual(active.path_started, 3)
        self.assertIsNone(active.pose)
        completed = parse_snapshot(prefix + b"DONE 0 1 11 2 22 3 33 4 44 5 55 12000 2500 2510 2520 2530 2540", 0)
        self.assertEqual(completed.pose[3], (4, 44))
        self.assertEqual(completed.path_started, 0)
        self.assertEqual(completed.measurements.voltage_mv, 12000)
        self.assertIsNone(parse_snapshot(prefix + b"POSITION -1", 0))

    def test_link_streams_path_in_order_with_bounded_buffer_and_cancels_on_stop(self):
        link = ManualLink()
        segments = tuple(tuple(value + index for value in range(60)) for index in range(12))
        command_id = link.start_linear_path(segments)
        keep = f"RC2_KEEP {command_id}\n".encode("ascii")
        _, payload, request = link.take()
        self.assertTrue(payload.startswith(f"RC2_PATH 12 {command_id} ".encode("ascii")))
        self.assertLess(len(payload), 512)
        self.assertEqual(request, command_id)
        for index in range(1, 9):
            expected = [segments[index][base + offset] for base in range(0, 60, 15) for offset in (12, 2)]
            command = " ".join(map(str, (command_id, index, *expected)))
            self.assertEqual(link.take()[1], keep + f"RC2_SEG {command}\n".encode("ascii"))
        self.assertEqual(link.take()[1], keep)
        link.report_path_progress(parse_snapshot(b"RC2_VIEW/C 0 0 0 FAEHRT 000000000 000 2 0 POSITION 3", 0))
        self.assertEqual(link.take()[1], keep)
        progress = f"RC2_VIEW/C 0 0 0 FAEHRT 000000000 000 2 {command_id} POSITION 3".encode("ascii")
        link.report_path_progress(parse_snapshot(progress, 0))
        self.assertTrue(link.take()[1].startswith(keep + f"RC2_SEG {command_id} 9 ".encode("ascii")))
        link.stop()
        self.assertEqual(link.take()[1], b"RC2_STOP\n")

    def test_stop_cancels_unsent_start(self):
        link = ManualLink()
        arguments = home_all_arguments(load_profile(profile_path()))
        link.start_job(arguments)
        link.stop()
        self.assertEqual(link.take()[1], b"RC2_STOP\n")

    def test_teach_points_are_saved_and_read_in_order(self):
        source = "/JOB\n//NAME Cube1\n//POS\n///NPOS 0,0,0,0,0,0\n//INST\nNOP\nRC2_HOME ALL\nEND\n"
        references = teach_references(load_profile(profile_path()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Cube1.JBI"
            path.write_text(source, encoding="utf-8")
            job = append_cube_waypoint(load_job(path), (1, 2, 3, 4), references)
            job = append_cube_waypoint(job, (5, 6, 7, 8), references)
            self.assertTrue(job.home_all)
            self.assertEqual(job.waypoints, (JobMove((1, 2, 3, 4), Decimal(100)),
                                             JobMove((5, 6, 7, 8), Decimal(100))))
            self.assertEqual(job.references, references)
            path.write_text(job.text.replace("RC2_MOVEJ C00001", "RC2_MOVEJ C99999"), encoding="utf-8")
            self.assertFalse(load_job(path).home_all)

    def test_speed_in_rc2_job_with_different_job_name_survives_teaching(self):
        source = "/JOB\n//NAME Prog1\n//POS\n///NPOS 0,0,0,0,0,0\n//INST\nNOP\nRC2_HOME ALL\nEND\n"
        references = teach_references(load_profile(profile_path()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Prog1.JBI"
            path.write_text(source, encoding="utf-8")
            job = append_cube_waypoint(load_job(path), (1, 2, 3, 4), references)
            edited = job.text.replace("RC2_MOVEJ C00000", "RC2_MOVEJ C00000 VJ=12,5")
            path.write_text(edited, encoding="utf-8")
            saved = append_cube_waypoint(load_job(path), (5, 6, 7, 8), references)
            self.assertEqual(tuple(move.speed_percent for move in saved.waypoints),
                             (Decimal("12.5"), Decimal(100)))
            for invalid in ("0", "-25", "125", "NaN"):
                with self.subTest(invalid=invalid):
                    path.write_text(edited.replace("12,5", invalid), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "VJ"):
                        load_job(path)

    def test_movej_and_movel_can_share_a_position(self):
        source = "/JOB\n//NAME Prog1\n//POS\n///NPOS 0,0,0,0,0,0\n//INST\nNOP\nRC2_HOME ALL\nEND\n"
        references = teach_references(load_profile(profile_path()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Prog1.JBI"
            path.write_text(source, encoding="utf-8")
            job = append_cube_waypoint(load_job(path), (1, 2, 3, 4), references, linear=True)
            self.assertIn("RC2_MOVEL C00000", job.text)
            path.write_text(job.text.replace("END", "RC2_MOVEJ C00000\nEND"), encoding="utf-8")
            job = load_job(path)
            self.assertEqual(tuple(move.linear for move in job.waypoints), (True, False))
            job = delete_job_step(job, 1)
            self.assertTrue(job.home_all)
            self.assertEqual(job.positions, 1)
            self.assertTrue(job.waypoints[0].linear)
            job = delete_job_step(job, 0)
            self.assertTrue(job.home_all)
            self.assertEqual(job.positions, 0)
            self.assertFalse(job.references)

    def test_job_waits_for_drive_toggle_to_finish(self):
        link = ManualLink()
        link.switch_drives(False)

        with self.assertRaises(RuntimeError):
            link.start_job(tuple(range(48)))

    def test_output_steps_are_inserted_and_loaded_in_job_order(self):
        source = "/JOB\n//NAME Prog1\n//POS\n///NPOS 0,0,0,0,0,0\n//INST\nNOP\nRC2_HOME ALL\nEND\n"
        references = teach_references(load_profile(profile_path()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Prog1.JBI"
            path.write_text(source, encoding="utf-8")
            job = append_cube_waypoint(load_job(path), (1, 2, 3, 4), references)
            job = append_cube_waypoint(job, (5, 6, 7, 8), references)
            job = insert_job_output(job, JobOutput(0, True), after=0)
            job = insert_job_output(job, JobOutput(0, False))
            self.assertEqual(job.steps, (
                JobMove((1, 2, 3, 4), Decimal(100)), JobOutput(0, True),
                JobMove((5, 6, 7, 8), Decimal(100)), JobOutput(0, False),
            ))
            self.assertEqual(job.positions, 2)
            self.assertIn("RC2_DOUT DO1 ON", job.text)
            path.write_text(job.text.replace("RC2_DOUT DO1 ON", "RC2_DOUT DO2 ON"), encoding="utf-8")
            self.assertFalse(load_job(path).home_all)

    def test_job_output_is_tagged_sent_once_and_can_be_cancelled(self):
        link = ManualLink()
        request = link.start_job_output(2, True)
        self.assertEqual(link.take(), (0, b"RC2_STOP\nRC2_DO 2 1\n", request))
        self.assertEqual(link.take(), (0, b"RC2_STOP\n", request))
        link.start_job_output(0, True)
        link.stop()
        self.assertEqual(link.take(), (0, b"RC2_STOP\n", None))


if __name__ == "__main__":
    unittest.main()
