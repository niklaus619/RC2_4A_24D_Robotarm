"""Struktur und Vorschau eines lokalen INFORM-Jobs."""

from dataclasses import dataclass
from pathlib import Path
import re


MAX_JOB_BYTES = 2 * 1024 * 1024
POSITION = re.compile(r"^\s*(?:C|BC|EC|P|BP|EX)\d+\s*=", re.IGNORECASE)


@dataclass(frozen=True)
class InformJob:
    path: Path
    name: str
    text: str
    positions: int
    instructions: int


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
        line for line in sections[instructions + 1:]
        if line and not line.startswith(("//", "'"))
    ]
    if not commands or commands[0] != "NOP" or commands[-1] != "END":
        raise ValueError("Der Anweisungsteil muss mit NOP beginnen und mit END enden.")
    return InformJob(
        path=path,
        name=names[0],
        text="\n".join(lines),
        positions=sum(bool(POSITION.match(line)) for line in lines[positions + 1:instructions]),
        instructions=len(commands) - 2,
    )
