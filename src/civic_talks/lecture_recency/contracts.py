from dataclasses import dataclass, field

from ..contracts import CourseSlotMatch


@dataclass(frozen=True)
class CourseSlotContext:
    talk_matches: tuple[CourseSlotMatch, ...]
    held: dict[str, int]
    talk_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CourseSlotReading:
    value: float
    observed_at: int
    talk_version: int
    marker: str


@dataclass(frozen=True)
class CourseSlotHold:
    code: str
