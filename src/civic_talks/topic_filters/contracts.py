from dataclasses import dataclass, field

from ..contracts import AttendanceNeed, Rejected, finite, words

AREA = 'neighborhood'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class AttendanceNeedQuery:
    attendance_need: AttendanceNeed
    talk_terms: tuple[str, ...]
    talk_area: str
    talk_minimum: float
    required: frozenset[str]
    talk_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_opening_slate: str | None = None
    talk_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class AttendanceNeedDraft:
    text: str
    talk_area: str
    talk_minimum: float
    talk_terms: tuple[str, ...] = ()
    talk_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_opening_slate: str | None = None


def start(attendance_need, rules):
    talk_chosen = attendance_need.options.get(AREA, rules.get('neighborhood_default', ''))
    if not isinstance(talk_chosen, str) or len(talk_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    talk_minimum = finite(attendance_need.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(attendance_need.options.get('attendance_need_requires', []), 'attendance_need_requires')
    return AttendanceNeedDraft(attendance_need.text, talk_chosen.strip().casefold(), talk_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(talk_rules):
    areas = talk_rules.get('neighborhood_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'neighborhood_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = talk_rules.get('neighborhood_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, talk_rules):
    if 'attendance_need_allowed_facets' not in talk_rules:
        return
    allowed = {tag.casefold() for tag in words(talk_rules['attendance_need_allowed_facets'], 'attendance_need_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


ATTENDANCE_NEED = {'expected_turnout': (200.0, 'max'), 'booking_lead_minutes': (240.0, 'min'), 'translation_capacity': (40.0, 'min'), 'seating_delay_minutes': (70.0, 'max')}


def read_attendance_need(options):
    talk_payload = options.get('attendance_need', {})
    if not isinstance(talk_payload, dict):
        raise Rejected('invalid-talk-requirements', 'supply requirements as named measurements')
    unknown = talk_payload.keys() - ATTENDANCE_NEED.keys()
    if unknown:
        raise Rejected('unsupported-talk-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=ATTENDANCE_NEED[name][0])
            for name, value in talk_payload.items()}
