"""Kartesische Teach-Schritte aus vermessenen Drehachsen und Werkzeugdaten."""

from dataclasses import dataclass
import json
from math import cos, isfinite, radians, sin, sqrt

from achsprofil import limit_value, profile_path
from home_all import HOME_AXES, TEACH_AXES, home_all_arguments, teach_references

Vector = tuple[float, float, float]


def add(a: Vector, b: Vector) -> Vector:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def scale(v: Vector, factor: float) -> Vector:
    return (v[0] * factor, v[1] * factor, v[2] * factor)


def subtract(a: Vector, b: Vector) -> Vector:
    return add(a, scale(b, -1))


def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b))


def cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(vector: Vector) -> float:
    return sqrt(dot(vector, vector))


def unit(vector: Vector) -> Vector:
    length = norm(vector)
    if length < 1e-9:
        raise ValueError("Eine Achsrichtung hat die Länge null.")
    return scale(vector, 1 / length)


def vector(values) -> Vector:
    if not isinstance(values, list) or len(values) != 3 or any(
        type(v) not in (int, float) or not isfinite(v) or abs(v) > 100_000 for v in values
    ):
        raise ValueError("Jeder Punkt und jede Richtung braucht drei gültige Zahlen.")
    return tuple(values)


def rotate(v: Vector, direction: Vector, angle: float) -> Vector:
    c, s = cos(angle), sin(angle)
    return add(add(scale(v, c), scale(cross(direction, v), s)), scale(direction, dot(direction, v) * (1 - c)))


@dataclass(frozen=True)
class Geometry:
    joints: tuple[tuple[Vector, Vector], ...]
    origin: Vector
    basis: tuple[Vector, Vector, Vector]

    def forward(self, angles: tuple[float, ...]):
        # Gelenke sind im gemeinsamen Weltkoordinatensystem der Referenzpose angegeben.
        position, directions = self.origin, self.basis
        for (pivot, axis), angle in reversed(tuple(zip(self.joints, angles, strict=True))):
            angle = radians(angle)
            position = add(pivot, rotate(subtract(position, pivot), axis, angle))
            directions = tuple(rotate(direction, axis, angle) for direction in directions)
        return position, directions


def load_geometry(profile) -> Geometry:
    path = profile_path().with_name("geometrie.json")
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("Axis/geometrie.json muss ein JSON-Objekt enthalten.")
    if data.get("freigegeben") is not True:
        raise ValueError("Für Global und TCP die Geometrie in Axis/geometrie.json vermessen und freigeben.")
    if data.get("referenzsignaturen") != list(teach_references(profile)):
        raise ValueError("Die Geometrie gehört zu einem anderen Achsprofil oder Referenzstand.")
    if any(profile[axis]["einheit"] != "°" for axis in TEACH_AXES):
        raise ValueError("Global und TCP benötigen vier Drehachsen in Grad.")
    try:
        joints = tuple(
            (vector(data["achsen"][axis]["punkt_mm"]), unit(vector(data["achsen"][axis]["richtung"])))
            for axis in TEACH_AXES
        )
        tcp = data["tcp"]
        x, z = unit(vector(tcp["x"])), unit(vector(tcp["z"]))
        if abs(dot(x, z)) > .01:
            raise ValueError("Die TCP-Richtungen X und Z müssen rechtwinklig sein.")
        y = unit(cross(z, x))
        return Geometry(joints, vector(tcp["position_mm"]), (x, y, cross(x, y)))
    except (KeyError, TypeError) as error:
        raise ValueError("Axis/geometrie.json enthält keine vollständige Achs- und TCP-Geometrie.") from error


def jog_arguments(geometry: Geometry, profile, steps: tuple[int, ...], axis: int, distance: float, *, tool: bool):
    if not .1 <= abs(distance) <= 1:
        raise ValueError("Die kartesische Schrittweite muss zwischen 0,1 und 1 mm liegen.")
    conversions = tuple(limit_value(profile[axis]["schritte_pro_einheit"]) for axis in TEACH_AXES)
    start = tuple(step / conversion for step, conversion in zip(steps, conversions))
    origin, basis = geometry.forward(start)
    direction = basis[axis] if tool else tuple(float(i == axis) for i in range(3))
    target = add(origin, scale(direction, distance))
    angles = list(start)
    for _ in range(12):
        position, _ = geometry.forward(angles)
        error = subtract(target, position)
        if norm(error) < .01:
            break
        columns = []
        for i in range(3):
            trial = angles.copy()
            trial[i] += .01
            moved, _ = geometry.forward(trial)
            columns.append(scale(subtract(moved, position), 100))
        a, b, c = columns
        determinant = dot(a, cross(b, c))
        if abs(determinant) < .02 * max(norm(a) * norm(b) * norm(c), 1e-8):
            raise ValueError("Kartesische Richtung in der aktuellen Gelenkstellung nicht eindeutig.")
        correction = (dot(error, cross(b, c)), dot(a, cross(error, c)), dot(a, cross(b, error)))
        for i, amount in enumerate(correction):
            angles[i] += amount / determinant
        if any(abs(angle - previous) > 3 for angle, previous in zip(angles, start)):
            raise ValueError("Der kartesische Schritt würde eine Achse um mehr als 3° bewegen.")

    goal = tuple(round(angle * conversion) for angle, conversion in zip(angles, conversions))
    rounded = tuple(step / conversion for step, conversion in zip(goal, conversions))
    if any(abs(angle - previous) > 3 for angle, previous in zip(rounded, start)):
        raise ValueError("Die Schrittauflösung würde eine Achse um mehr als 3° bewegen.")
    actual, _ = geometry.forward(rounded)
    if steps == goal or norm(subtract(target, actual)) > .05:
        raise ValueError("Der kartesische Schritt ist mit der aktuellen Stellung oder Schrittauflösung nicht erreichbar.")
    arguments = list(home_all_arguments(profile, goal))
    # Die Achsen erreichen das kleine Teilstück mit ähnlicher Fahrzeit. A4 bleibt stehen.
    deltas = dict(zip(TEACH_AXES, (abs(end - begin) for begin, end in zip(steps, goal))))
    travel_time = max(
        deltas[name] / min(arguments[15 * index + 2], 8 * conversions[TEACH_AXES.index(name)])
        for index, name in enumerate(HOME_AXES)
    )
    for index, name in enumerate(HOME_AXES):
        base = 15 * index
        rate = max(1, int(deltas[name] / travel_time))
        arguments[base + 2:base + 4] = [rate, rate]
        arguments[base + 10:base + 12] = [0, 0]
    return tuple(arguments)
