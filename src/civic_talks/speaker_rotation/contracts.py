from dataclasses import dataclass, field

from ..contracts import CourseSlotMatch


@dataclass(frozen=True)
class CourseSlotSelection:
    found: tuple[CourseSlotMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CourseSlotMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, talk_match):
        return cls(talk_match.talk_score, talk_match.talk_signals['program_observed_value'], talk_match.talk_signals.get('program_clearance_quantity') or 0.0)
