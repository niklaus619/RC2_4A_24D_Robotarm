import unittest

from achsprofil import blank_profile
from home_all import HOME_AXES, TEACH_AXES
from kinematik import Geometry, add, jog_arguments, linear_segments, norm, scale, subtract


class KinematikTests(unittest.TestCase):
    def setUp(self):
        # A synthetic arm with different world and tool directions.
        self.geometry = Geometry(
            (((0, 0, 0), (0, 0, 1)), ((0, 0, 100), (0, 1, 0)),
             ((120, 0, 100), (0, 1, 0)), ((220, 0, 100), (1, 0, 0))),
            (225, 0, 100), ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        )
        self.profile = blank_profile()
        self.conversions = (250, 250, 250, 250)
        for axis, slot, pin, conversion in zip(TEACH_AXES, ("X", "Y", "Z", "E0"), ("D3", "D2", "D14", "D15"),
                                                self.conversions):
            self.profile[axis].update(
                steckplatz=slot, referenz=f"{pin} LOW", einheit="°", schritte_pro_einheit=str(conversion),
                jog_rate="1000", messweg="360", richtung="Normal", referenzrichtung="−",
            )

    def test_world_and_tool_targets_hold_a4_and_follow_requested_direction(self):
        angles = (30, 30, 30, 60)
        steps = tuple(round(angle * conversion) for angle, conversion in zip(angles, self.conversions))
        before, basis = self.geometry.forward(angles)
        for tool in (False, True):
            for axis in range(3):
                with self.subTest(tool=tool, axis=axis):
                    command = jog_arguments(self.geometry, self.profile, steps, axis, 1, tool=tool)
                    goals = dict(zip(HOME_AXES, command[12::15]))
                    self.assertEqual(goals["A4"], steps[3])
                    after, _ = self.geometry.forward(tuple(
                        goals[name] / conversion for name, conversion in zip(TEACH_AXES, self.conversions)
                    ))
                    direction = basis[axis] if tool else tuple(float(i == axis) for i in range(3))
                    self.assertLessEqual(norm(subtract(after, add(before, direction))), .05)

    def test_rejects_singular_motion(self):
        with self.assertRaisesRegex(ValueError, "nicht eindeutig"):
            jog_arguments(self.geometry, self.profile, (0, 0, 0, 0), 0, 1, tool=False)

    def test_linear_segments_follow_tcp_chord_and_reach_exact_taught_steps(self):
        initial = (30, 30, 30, 60)
        final = (41, 32, 35, 58)
        start, goal = (tuple(round(angle * conversion) for angle, conversion in zip(pose, self.conversions))
                       for pose in (initial, final))
        segments = linear_segments(self.geometry, self.profile, start, goal)
        self.assertGreater(len(segments), 1)
        origin, _ = self.geometry.forward(initial)
        destination, _ = self.geometry.forward(final)
        chord = subtract(destination, origin)
        previous = start
        for segment in segments:
            self.assertEqual(segment.start, previous)
            targets = dict(zip(HOME_AXES, segment.arguments[12::15]))
            endpoint = tuple(targets[axis] for axis in TEACH_AXES)
            for fraction in (.25, .5, .75, 1):
                angles = tuple((a + fraction * (b - a)) / conversion
                               for a, b, conversion in zip(previous, endpoint, self.conversions))
                actual, _ = self.geometry.forward(angles)
                offset = subtract(actual, origin)
                projection = sum(a * b for a, b in zip(offset, chord)) / norm(chord)**2
                self.assertLessEqual(norm(subtract(offset, scale(chord, projection))), .05)
            previous = endpoint
        self.assertEqual(previous, goal)

    def test_linear_segments_reject_software_limit_before_motion(self):
        with self.assertRaisesRegex(ValueError, "Softwaregrenzen"):
            linear_segments(self.geometry, self.profile, (7500, 7500, 7500, 0), (10**6, 7500, 7500, 0))
