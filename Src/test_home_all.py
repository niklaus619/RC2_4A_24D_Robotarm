import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from achsprofil import load_profile, profile_path
from home_all import HOME_AXES, home_all_arguments, teach_references
from inform_job import append_cube_waypoint, load_job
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
            self.assertEqual(job.waypoints, ((1, 2, 3, 4), (5, 6, 7, 8)))
            self.assertEqual(job.references, references)
            path.write_text(job.text.replace("RC2_MOVEJ C00001", "RC2_MOVEJ C99999"), encoding="utf-8")
            self.assertFalse(load_job(path).home_all)

    def test_job_waits_for_drive_toggle_to_finish(self):
        link = ManualLink()
        link.switch_drives(False)

        with self.assertRaises(RuntimeError):
            link.start_job(tuple(range(48)))


if __name__ == "__main__":
    unittest.main()
