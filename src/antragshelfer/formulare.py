import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag
from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject

from antragshelfer.errors import HelperError
from antragshelfer.sources import normalize

HINTS_URL = "https://www.arbeitsagentur.de/grundsicherung/ausfuellhinweise"
FORM_BASE = "https://www.arbeitsagentur.de/datei"
QUESTION_START = re.compile(r"(?<![0-9])([0-9]{1,3}) ")
SECTION_LINE = re.compile(r"^([A-Z])\.\s+(\S.*)$")
HINT_REFERENCE = re.compile(r"\(Hinweis(?:e)? ([^)]+)\)")
FORM_REFERENCE = re.compile(r"Anlage ([A-Z][A-Z0-9]{1,3})\b")
SKIP_REFERENCE = re.compile(r"weiter mit ([0-9]{1,3})")
TOOLTIP_NUMBER = re.compile(r"^\s*([0-9]{1,3})\s*-\s*")
TOOLTIP_TABLE = re.compile(r"^\s*Tabelle ([0-9]{1,3})")
TOOLTIP_OPTION = re.compile(r"^Option ([0-9]+) von [0-9]+ - ")
TOOLTIP_ROW = re.compile(r" - Zeile ([0-9]+)$")
STAND = re.compile(r"Jobcenter-[A-Z0-9]+ - ([0-9]{2}/[0-9]{4})")
GENDER_SLASH = re.compile(r"\b(\w+)/in\b")
RADIO_FLAG = 1 << 15
RECT_CORNERS = 4
OFF_STATE = "/Off"
OPTION_SEPARATOR = re.compile(r"\s{2,}")
PAGE_HEADER = re.compile(r"Seite [0-9]+ von [0-9]+Jobcenter-[^\n]*\n?")
QUESTION_END = ("?", ".", ")")


@dataclass(frozen=True, slots=True)
class FormSpec:
    key: str
    file: str
    title: str


FORMS = (
    FormSpec("HA", "antrag-sgb2_ba042689.pdf", "Hauptantrag"),
    FormSpec("WBA", "weiterbewilligung-sgb2_ba147844.pdf", "Weiterbewilligungsantrag"),
    FormSpec("VM", "anlagevm_ba033055.pdf", "Anlage VM – Vermögen"),
    FormSpec("EK", "anlageek_ba032960.pdf", "Anlage EK – Einkommen"),
    FormSpec("EKS", "anlageeks_ba033540.pdf", "Anlage EKS – Einkommen aus Selbständigkeit"),
    FormSpec("KDU", "anlagekdu_ba032980.pdf", "Anlage KDU – Unterkunft und Heizung"),
    FormSpec("WEP", "anlagewep_ba033100.pdf", "Anlage WEP – weitere Person ab 15 Jahren"),
    FormSpec("KI", "anlageki_ba033000.pdf", "Anlage KI – Kind unter 15 Jahren"),
    FormSpec("HG", "anlagehg_ba032950.pdf", "Anlage HG – Haushaltsgemeinschaft"),
    FormSpec("SV", "anlagesv_ba033005.pdf", "Anlage SV – Sozialversicherung"),
    FormSpec("BB", "anlagebb_ba032985.pdf", "Anlage BB – besonderer Bedarf"),
    FormSpec("MEB", "anlagemeb_ba032955.pdf", "Anlage MEB – Mehrbedarf für Ernährung"),
    FormSpec("UH1", "anlageuh1_ba032990.pdf", "Anlage UH1 – Trennungs- und Ehegattenunterhalt"),
    FormSpec("UH2", "anlageuh2_ba032995.pdf", "Anlage UH2 – Unterhalt wegen Kinderbetreuung"),
    FormSpec("UH3", "anlageuh3_ba033050.pdf", "Anlage UH3 – Kindesunterhalt"),
    FormSpec(
        "VE", "anlageve_ba033130.pdf", "Anlage VE – Verantwortungs- und Einstehensgemeinschaft"
    ),
    FormSpec("UF", "anlageuf_ba032970.pdf", "Anlage UF – Unfall oder Schaden durch Dritte"),
)
FORMS_BY_KEY = {spec.key: spec for spec in FORMS}


@dataclass(frozen=True, slots=True)
class Hint:
    title: str
    text: str
    url: str
    stand: str


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    kind: str
    page: int
    rect: tuple[float, float, float, float]
    label: str
    value: str | None = None
    row: int | None = None


@dataclass(slots=True)
class Question:
    number: int
    text: str
    page: int
    fields: list[Field] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    forms: list[str] = field(default_factory=list)
    skip_to: int | None = None
    note: str = ""
    section: tuple[str, str] = ("", "")


@dataclass(slots=True)
class Section:
    letter: str
    title: str
    questions: list[Question] = field(default_factory=list)
    note: str = ""


@dataclass(frozen=True, slots=True)
class Form:
    key: str
    file: str
    title: str
    stand: str
    url: str
    pages: int
    sections: list[Section]


def hint_key(title: str) -> str:
    gendered = GENDER_SLASH.sub(r"\1in \1", title)
    return re.sub(r"[^a-zäöüß]+", " ", gendered.lower()).strip()


def ausfuellhinweise(html: str) -> dict[str, Hint]:
    main = BeautifulSoup(html, "lxml").find("main")
    if not isinstance(main, Tag):
        raise HelperError(f"{HINTS_URL} has no main content")
    hints: dict[str, Hint] = {}
    for item in main.select("div.accordion-item"):
        button = item.find("button")
        panel = item.select_one(".accordion-collapse, .accordion-body")
        if not isinstance(button, Tag) or panel is None:
            continue
        title = normalize(button.get_text(" "))
        text = normalize(panel.get_text(" "))
        stand = re.search(r"Stand: ([0-9]{2}/[0-9]{4})", text)
        text = re.sub(r"\s*Stand: [0-9]{2}/[0-9]{4}\s*$", "", text)
        hints[hint_key(title)] = Hint(title, text, HINTS_URL, stand.group(1) if stand else "")
    return hints


def _field_kind(name: str, field_type: str, flags: int) -> str:
    if field_type == "/Btn":
        return "radio" if flags & RADIO_FLAG else "check"
    if name.startswith("date"):
        return "date"
    if name.startswith("numf"):
        return "number"
    if name.startswith("txtarea"):
        return "area"
    return "text"


def _inherited(widget: DictionaryObject, key: str) -> Any:
    node: DictionaryObject | None = widget
    while node is not None:
        if key in node:
            return node[key]
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return None


def _on_state(widget: DictionaryObject) -> str | None:
    appearance = widget.get("/AP")
    if appearance is None:
        return None
    states = [str(state) for state in appearance.get_object().get("/N", {}) if state != OFF_STATE]
    return states[0].lstrip("/") if states else None


@dataclass(frozen=True, slots=True)
class Tooltip:
    number: int | None
    question: str
    label: str
    option: int | None
    row: int | None


def parse_tooltip(tooltip: str) -> Tooltip:
    number_match = TOOLTIP_NUMBER.match(tooltip) or TOOLTIP_TABLE.match(tooltip)
    number = int(number_match.group(1)) if number_match else None
    rest = TOOLTIP_NUMBER.sub("", tooltip, count=1).strip()
    row_match = TOOLTIP_ROW.search(rest)
    rest = TOOLTIP_ROW.sub("", rest)
    option_match = TOOLTIP_OPTION.match(rest)
    rest = TOOLTIP_OPTION.sub("", rest)
    parts = rest.split(" - ")
    if option_match or row_match:
        question, label = parts[0], parts[1] if len(parts) > 1 else parts[0]
    else:
        question, label = parts[0], parts[-1]
    return Tooltip(
        number,
        normalize(question),
        normalize(label),
        int(option_match.group(1)) if option_match else None,
        int(row_match.group(1)) if row_match else None,
    )


def _widgets(reader: PdfReader) -> Iterator[tuple[int, DictionaryObject]]:
    for page_number, page in enumerate(reader.pages, start=1):
        for annotation in page.get("/Annots") or []:
            widget = annotation.get_object()
            if widget.get("/Subtype") == "/Widget":
                yield page_number, widget


@dataclass(slots=True)
class Block:
    text: str = ""
    options: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    skip_to: int | None = None
    note: str = ""
    section: tuple[str, str] = ("", "")


def _clean_page(text: str) -> str:
    return PAGE_HEADER.sub("", text.replace("\t", " "))


def _options(lines: list[str]) -> list[str]:
    options: list[str] = []
    for line in lines:
        for part in OPTION_SEPARATOR.split(line.strip()):
            if not part:
                continue
            if part.startswith("(") and options:
                options[-1] = f"{options[-1]} {part}"
            else:
                options.append(part)
    return [normalize(option) for option in options]


class _BlockReader:
    def __init__(self) -> None:
        self.blocks: dict[int, Block] = {}
        self.section = ("", "")
        self.current: Block | None = None
        self.question_lines: list[str] = []
        self.option_lines: list[str] = []
        self.pending: list[str] = []
        self.in_question = False
        self.section_notes: dict[str, list[str]] = {}
        self.titles: dict[str, str] = {}

    def close(self) -> None:
        if self.current is None:
            return
        source = " ".join([self.current.note, *self.question_lines, *self.option_lines])
        if self.question_lines:
            text = HINT_REFERENCE.sub("", " ".join(self.question_lines))
            self.current.text = normalize(text)
        self.current.options = _options(self.option_lines)
        self.current.hints = [match.group(1) for match in HINT_REFERENCE.finditer(source)]
        skip = SKIP_REFERENCE.search(source)
        self.current.skip_to = int(skip.group(1)) if skip else None

    def start_questions(self, line: str, starts: list[re.Match[str]]) -> None:
        self.close()
        note = normalize(" ".join(self.pending))
        for index, match in enumerate(starts):
            number = int(match.group(1))
            self.current = self.blocks.setdefault(number, Block(section=self.section))
            self.current.note = note
            if index + 1 < len(starts):
                self.current.text = normalize(line[match.end() : starts[index + 1].start()])
        self.pending = []
        self.question_lines = [line[starts[-1].end() :]]
        self.option_lines = []
        single = len(starts) == 1
        self.in_question = single and not self.question_lines[0].rstrip().endswith(QUESTION_END)

    def read(self, line: str) -> None:
        section = SECTION_LINE.match(line.strip())
        if section:
            self.close()
            self.current = None
            self.section = (section.group(1), normalize(HINT_REFERENCE.sub("", section.group(2))))
            self.titles.setdefault(self.section[0], self.section[1])
            self.pending = []
            return
        starts = list(QUESTION_START.finditer(line))
        if starts and starts[0].start() == 0:
            self.start_questions(line, starts)
        elif line.strip().startswith("(Hinweis") and self.current is not None and not self.pending:
            self.question_lines.append(line)
        elif line.startswith(" ") and self.current is not None:
            self.option_lines.append(line)
            self.in_question = False
        elif self.in_question:
            self.question_lines.append(line)
            self.in_question = not line.rstrip().endswith(QUESTION_END)
        else:
            self.pending.append(line.strip())
            self.section_notes.setdefault(self.section[0], []).append(line.strip())


def parse_blocks(pages: list[str]) -> _BlockReader:
    reader = _BlockReader()
    for line in "\n".join(_clean_page(page) for page in pages).splitlines():
        reader.read(line)
    reader.close()
    return reader


def _rect(widget: DictionaryObject) -> tuple[float, float, float, float]:
    rect = widget.get("/Rect")
    if not isinstance(rect, ArrayObject) or len(rect) != RECT_CORNERS:
        raise HelperError(f"form field {widget.get('/T')} has no rectangle")
    left, bottom, right, top = (round(float(corner), 1) for corner in rect)
    return left, bottom, right, top


def _label(kind: str, tip: Tooltip, block: Block, radio_index: int) -> str:
    if kind == "radio":
        index = radio_index
    elif kind == "check" and tip.option is not None:
        index = tip.option - 1
    else:
        return tip.label
    return block.options[index] if index < len(block.options) else tip.label


def read_form(spec: FormSpec, path: Path) -> Form:
    reader = PdfReader(path)
    pages = [page.extract_text() or "" for page in reader.pages]
    stand = STAND.search(pages[0])
    parsed = parse_blocks(pages)
    blocks = parsed.blocks
    questions: dict[int, Question] = {}
    radio_counts: dict[str, int] = {}
    for page_number, widget in _widgets(reader):
        name = str(_inherited(widget, "/T") or "")
        tip = parse_tooltip(str(_inherited(widget, "/TU") or ""))
        if tip.number is None:
            continue
        kind = _field_kind(
            name, str(_inherited(widget, "/FT")), int(_inherited(widget, "/Ff") or 0)
        )
        value = _on_state(widget) if kind in {"check", "radio"} else None
        block = blocks.get(tip.number, Block())
        radio_index = radio_counts.get(name, 0)
        if kind == "radio":
            radio_counts[name] = radio_index + 1
        question = questions.get(tip.number)
        if question is None:
            question = Question(tip.number, block.text or tip.question, page_number)
            question.hints, question.skip_to, question.note = block.hints, block.skip_to, block.note
            question.section = block.section
            questions[tip.number] = question
        if any(f.name == name and f.value == value for f in question.fields):
            continue
        left, bottom, right, top = _rect(widget)
        label = _label(kind, tip, block, radio_index)
        question.fields.append(
            Field(name, kind, page_number, (left, bottom, right, top), label, value, tip.row)
        )
    sections: list[Section] = []
    for number in sorted(questions):
        question = questions[number]
        question.forms = sorted(
            {form for f in question.fields for form in FORM_REFERENCE.findall(f.label)}
        )
        letter, title = question.section
        if not sections or sections[-1].letter != letter:
            sections.append(Section(letter, title))
        sections[-1].questions.append(question)
    for letter, title in parsed.titles.items():
        if letter not in {section.letter for section in sections}:
            note = normalize(" ".join(parsed.section_notes.get(letter, [])))
            sections.append(Section(letter, title, [], note))
    sections.sort(key=lambda section: section.letter)
    return Form(
        spec.key,
        spec.file,
        spec.title,
        stand.group(1) if stand else "",
        f"{FORM_BASE}/{spec.file}",
        len(reader.pages),
        sections,
    )


def read_forms(directory: Path, specs: Iterable[FormSpec] = FORMS) -> list[Form]:
    return [read_form(spec, directory / spec.file) for spec in specs]


def download(client: httpx.Client, directory: Path) -> dict[str, Hint]:
    directory.mkdir(parents=True, exist_ok=True)
    for spec in FORMS:
        response = client.get(f"{FORM_BASE}/{spec.file}")
        response.raise_for_status()
        (directory / spec.file).write_bytes(response.content)
    response = client.get(HINTS_URL)
    response.raise_for_status()
    return ausfuellhinweise(response.text)


def read_hints(path: Path) -> dict[str, Hint]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {key: Hint(**hint) for key, hint in payload["hints"].items()}


def write_forms(forms: Iterable[Form], hints: dict[str, Hint], path: Path) -> None:
    payload = {
        "forms": [asdict(form) for form in forms],
        "hints": {key: asdict(hint) for key, hint in hints.items()},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
