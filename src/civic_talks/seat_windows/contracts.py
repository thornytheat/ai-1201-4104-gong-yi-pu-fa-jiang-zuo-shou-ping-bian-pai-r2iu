from dataclasses import dataclass

from ..contracts import CourseSlotMatch


@dataclass(frozen=True)
class CourseSlotScreening:
    talk_eligible: tuple[CourseSlotMatch, ...]
    talk_rejections: dict[str, int]


@dataclass(frozen=True)
class CourseSlotClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None
