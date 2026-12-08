import unittest

from achsprofil import blank_profile
from home_all import HOME_AXES, TEACH_AXES
from kinematik import Geometry, add, jog_arguments, norm, subtract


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
