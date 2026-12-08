"""Struktur und Vorschau eines lokalen INFORM-Jobs."""

from dataclasses import dataclass
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


MAX_JOB_BYTES = 2 * 1024 * 1024
POSITION = re.compile(r"^\s*(?:C|BC|EC|P|BP|EX)\d+\s*=", re.IGNORECASE)
CUBE_POSITION = re.compile(r"(C\d{5})=(-?\d+),(-?\d+),(-?\d+),(-?\d+)")
CUBE_MOVE = re.compile(r"RC2_MOVEJ (C\d{5})")
CUBE_REFERENCES = re.compile(r"///RC2REF (\d+),(\d+),(\d+),(\d+)")


@dataclass(frozen=True)
class InformJob:
    path: Path
    name: str
    text: str
    positions: int
    instructions: int
    home_all: bool
    waypoints: tuple[tuple[int, ...], ...] = ()
    references: tuple[int, ...] = ()


def cube_sequence(position_lines: list[str], instructions: list[str]):
    points = {}
    references = ()
    for line in position_lines:
        if not line or line.startswith("///NPOS "):
            continue
        if reference := CUBE_REFERENCES.fullmatch(line):
            if references:
                return None
            references = tuple(map(int, reference.groups()))
        elif position := CUBE_POSITION.fullmatch(line):
            name, *steps = position.groups()
            if name in points:
                return None
            points[name] = tuple(map(int, steps))
        else:
            return None
    if not instructions or instructions[0] != "RC2_HOME ALL":
        return None
    order = []
    for line in instructions[1:]:
        move = CUBE_MOVE.fullmatch(line)
        if move is None or move[1] not in points:
            return None
        order.append(move[1])
    if set(order) != points.keys() or bool(points) != bool(references):
        return None
    return tuple(points[name] for name in order), references


def load_job(path: Path) -> InformJob:
    with path.open("rb") as source:
        data = source.read(MAX_JOB_BYTES + 1)
    if len(data) > MAX_JOB_BYTES:
        raise ValueError("Die Jobdatei ist größer als 2 MiB.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    if "\x00" in text or any(ord(char) < 32 and char not in "\t\n\r" for char in text):
        raise ValueError("Die Datei enthält Binärdaten. Erwartet wird ein INFORM-Textjob.")

    lines = text.splitlines()
    sections = [line.strip().upper() for line in lines]
    try:
        header = sections.index("/JOB")
        positions = sections.index("//POS", header + 1)
        instructions = sections.index("//INST", positions + 1)
    except ValueError:
        raise ValueError("Erwartet werden die Abschnitte /JOB, //POS und //INST.") from None
    if any(sections[:header]):
        raise ValueError("Vor /JOB stehen unerwartete Zeilen.")

    names = [
        match.group(1)
        for line in lines[header + 1:positions]
        if (match := re.fullmatch(r"\s*//NAME\s+(\S+)\s*", line, re.IGNORECASE))
    ]
    if len(names) != 1:
        raise ValueError("Der Job braucht genau eine //NAME-Zeile.")
    commands = [
        line.strip() for line in sections[instructions + 1:]
        if line and not line.startswith(("//", "'"))
    ]
    if not commands or commands[0] != "NOP" or commands[-1] != "END":
        raise ValueError("Der Anweisungsteil muss mit NOP beginnen und mit END enden.")
    instruction_lines = commands[1:-1]
    sequence = (
        cube_sequence(sections[positions + 1:instructions], instruction_lines)
        if names[0].casefold() == "cube1" else None
    )
    return InformJob(
        path=path,
        name=names[0],
        text="\n".join(lines),
        positions=sum(bool(POSITION.match(line)) for line in lines[positions + 1:instructions]),
        instructions=len(instruction_lines),
        home_all=sequence is not None,
        waypoints=sequence[0] if sequence is not None else (),
        references=sequence[1] if sequence is not None else (),
    )


def append_cube_waypoint(job: InformJob, steps: tuple[int, ...], references: tuple[int, ...]) -> InformJob:
    current = load_job(job.path)
    if current.text != job.text or not current.home_all:
        raise ValueError("Cube1 wurde geändert. Lade den Job erneut.")
    if current.references and current.references != references:
        raise ValueError("Die gespeicherten Teach-Punkte gehören zu einem anderen Achsprofil.")
    index = len(current.waypoints)
    if index >= 100_000:
        raise ValueError("Die maximale Anzahl an Teach-Punkten ist erreicht.")
    lines = current.text.splitlines()
    sections = [line.strip().upper() for line in lines]
    positions = sections.index("//POS")
    instructions = sections.index("//INST", positions + 1)
    end = sections.index("END", instructions + 1)
    position_lines = [line for line in lines[positions + 1:instructions]
                      if not line.strip().upper().startswith("///NPOS ")]
    position_id = f"C{index:05d}"
    ids = {match[1] for line in position_lines if (match := CUBE_POSITION.fullmatch(line.strip().upper()))}
    while position_id in ids:
        index = (index + 1) % 100_000
        position_id = f"C{index:05d}"
    if not current.references:
        position_lines.append("///RC2REF " + ",".join(map(str, references)))
    position_lines.append(position_id + "=" + ",".join(map(str, steps)))
    content = "\n".join([*lines[:positions + 1], f"///NPOS {len(ids) + 1},0,0,0,0,0", *position_lines,
                         *lines[instructions:end], f"RC2_MOVEJ {position_id}", *lines[end:], ""])
    if len(content.encode("utf-8")) > MAX_JOB_BYTES:
        raise ValueError("Die Jobdatei würde grösser als 2 MiB.")
    output = NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=job.path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write(content)
        temporary.replace(job.path)
    finally:
        temporary.unlink(missing_ok=True)
    return load_job(job.path)
