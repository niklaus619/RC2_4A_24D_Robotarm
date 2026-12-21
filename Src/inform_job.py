"""Struktur und Vorschau eines lokalen INFORM-Jobs."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


MAX_JOB_BYTES = 2 * 1024 * 1024
POSITION = re.compile(r"^\s*(?:C|BC|EC|P|BP|EX)\d+\s*=", re.IGNORECASE)
CUBE_POSITION = re.compile(r"(C\d{5})=(-?\d+),(-?\d+),(-?\d+),(-?\d+)")
CUBE_MOVE = re.compile(r"RC2_MOVE([JL])\s+(C[0-9]{5})(?:\s+VJ=(\S+))?")
JOB_OUTPUT = re.compile(r"RC2_DOUT\s+DO([13])\s+(ON|OFF)")
JOB_WAIT = re.compile(r"RC2_WAIT\s+([0-9]+)")
OUTPUT_LABELS = {0: "Ventil", 2: "Pumpe"}
VJ_VALUE = re.compile(r"[0-9]{1,3}(?:[.,][0-9]{1,2})?")
CUBE_REFERENCES = re.compile(r"///RC2REF (\d+),(\d+),(\d+),(\d+)")


@dataclass(frozen=True)
class JobMove:
    steps: tuple[int, ...]
    speed_percent: Decimal
    linear: bool = False


@dataclass(frozen=True)
class JobOutput:
    channel: int
    enabled: bool

    @property
    def label(self) -> str:
        return f"{OUTPUT_LABELS[self.channel]} {'ein' if self.enabled else 'aus'}"


@dataclass(frozen=True)
class JobWait:
    milliseconds: int

    @property
    def label(self) -> str:
        return f"Warten {self.milliseconds} ms"


@dataclass(frozen=True)
class InformJob:
    path: Path
    name: str
    text: str
    positions: int
    instructions: int
    home_all: bool
    steps: tuple[JobMove | JobOutput | JobWait, ...] = ()
    references: tuple[int, ...] = ()

    @property
    def waypoints(self) -> tuple[JobMove, ...]:
        return tuple(step for step in self.steps if isinstance(step, JobMove))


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
    used_positions = set()
    steps = []
    for line in instructions[1:]:
        if output := JOB_OUTPUT.fullmatch(line):
            steps.append(JobOutput(int(output[1]) - 1, output[2] == "ON"))
            continue
        if wait := JOB_WAIT.fullmatch(line):
            steps.append(JobWait(int(wait[1])))
            continue
        if line.split()[0] == "RC2_WAIT":
            raise ValueError("RC2_WAIT benötigt eine ganze Anzahl Millisekunden, z. B. RC2_WAIT 5000.")
        move = CUBE_MOVE.fullmatch(line)
        if move is None or move[2] not in points:
            return None
        kind, position, text = move.groups()
        speed = Decimal(100)
        if text is not None:
            if kind == "L":
                raise ValueError(f"{position}: VJ ist nur für RC2_MOVEJ zulässig.")
            if not VJ_VALUE.fullmatch(text):
                raise ValueError(f"{position}: VJ muss eine Prozentzahl von 0,01 bis 100 sein.")
            speed = Decimal(text.replace(",", "."))
            if not 0 < speed <= 100:
                raise ValueError(f"{position}: VJ muss eine Prozentzahl von 0,01 bis 100 sein.")
        used_positions.add(position)
        steps.append(JobMove(points[position], speed, linear=kind == "L"))
    if used_positions != points.keys() or bool(points) != bool(references):
        return None
    return tuple(steps), references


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
    sequence = cube_sequence(sections[positions + 1:instructions], instruction_lines)
    return InformJob(
        path=path,
        name=names[0],
        text="\n".join(lines),
        positions=sum(bool(POSITION.match(line)) for line in lines[positions + 1:instructions]),
        instructions=len(instruction_lines),
        home_all=sequence is not None,
        steps=sequence[0] if sequence is not None else (),
        references=sequence[1] if sequence is not None else (),
    )


def editable_job(job: InformJob) -> InformJob:
    current = load_job(job.path)
    if current.text != job.text or not current.home_all:
        raise ValueError("Die Jobdatei wurde geändert. Lade den Job erneut.")
    return current


def append_cube_waypoint(job: InformJob, steps: tuple[int, ...], references: tuple[int, ...], *,
                         linear: bool = False) -> InformJob:
    current = editable_job(job)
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
    command = "RC2_MOVEL" if linear else "RC2_MOVEJ"
    return save_job_lines(job.path, [*lines[:positions + 1], f"///NPOS {len(ids) + 1},0,0,0,0,0", *position_lines,
                                    *lines[instructions:end], f"{command} {position_id}", *lines[end:]])


def insert_job_output(job: InformJob, output: JobOutput, after: int | None = None) -> InformJob:
    if output.channel not in OUTPUT_LABELS:
        raise ValueError("Nur Ventil und Pumpe können als Schaltpunkte gespeichert werden.")
    state = "ON" if output.enabled else "OFF"
    return _insert_job_command(job, f"RC2_DOUT DO{output.channel + 1} {state}", after)


def insert_job_wait(job: InformJob, wait: JobWait, after: int | None = None) -> InformJob:
    if type(wait.milliseconds) is not int or wait.milliseconds < 0:
        raise ValueError("Die Pause braucht eine ganze Anzahl Millisekunden ab 0.")
    return _insert_job_command(job, f"RC2_WAIT {wait.milliseconds}", after)


def _insert_job_command(job: InformJob, command: str, after: int | None) -> InformJob:
    current = editable_job(job)
    lines = current.text.splitlines()
    sections = [line.strip().upper() for line in lines]
    instructions = sections.index("//INST")
    end = sections.index("END", instructions + 1)
    if after is None:
        index = end
    else:
        if not 0 <= after < len(current.steps):
            raise ValueError("Der ausgewählte Teach-Punkt existiert nicht mehr.")
        commands = [index for index in range(instructions + 1, end)
                    if sections[index] and not sections[index].startswith(("//", "'"))]
        index = commands[after + 2] + 1
    lines.insert(index, command)
    return save_job_lines(job.path, lines)


def delete_job_step(job: InformJob, step_index: int) -> InformJob:
    current = editable_job(job)
    if not 0 <= step_index < len(current.steps):
        raise ValueError("Der ausgewählte Teach-Punkt existiert nicht mehr.")

    lines = current.text.splitlines()
    sections = [line.strip().upper() for line in lines]
    positions = sections.index("//POS")
    instructions = sections.index("//INST", positions + 1)
    commands = [index for index in range(instructions + 1, len(lines))
                if sections[index] and not sections[index].startswith(("//", "'"))]
    command_index = commands[step_index + 2]  # NOP und RC2_HOME ALL stehen vor den Teach-Punkten.
    move = CUBE_MOVE.fullmatch(sections[command_index])
    del lines[command_index]
    if move is None or any(
        other[2] == move[2] for index in commands if index != command_index
        if (other := CUBE_MOVE.fullmatch(sections[index]))
    ):
        return save_job_lines(job.path, lines)

    count = current.positions - 1
    position_lines = []
    for index in range(positions + 1, instructions):
        line = sections[index]
        if line.startswith("///NPOS "):
            continue
        if (point := CUBE_POSITION.fullmatch(line)) and point[1] == move[2]:
            continue
        if count == 0 and CUBE_REFERENCES.fullmatch(line):
            continue
        position_lines.append(lines[index])
    lines[positions + 1:instructions] = [f"///NPOS {count},0,0,0,0,0", *position_lines]
    return save_job_lines(job.path, lines)


def save_job_lines(path: Path, lines: list[str]) -> InformJob:
    content = "\n".join([*lines, ""])
    if len(content.encode("utf-8")) > MAX_JOB_BYTES:
        raise ValueError("Die Jobdatei würde grösser als 2 MiB.")
    output = NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return load_job(path)
