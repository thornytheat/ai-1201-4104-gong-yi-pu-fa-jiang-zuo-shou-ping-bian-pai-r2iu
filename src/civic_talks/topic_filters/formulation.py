import re
import unicodedata

from ..contracts import Rejected, words
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def talk_tokens(text):
    return tuple(talk_token.text for talk_token in lex(text))


def talk_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(talk_rules):
    entries = talk_rules.get('attendance_need_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    talk_cleaned_aliases = {}
    for source, talk_target in entries.items():
        if not isinstance(talk_target, str) or len(source) > 120 or len(talk_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = talk_tokens(source), talk_tokens(talk_target)
        if not original or not replacement or (original in talk_cleaned_aliases and talk_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        talk_cleaned_aliases[original] = replacement
    return talk_cleaned_aliases


def expand(text, talk_dictionary):
    tokens = lex(text)
    talk_terms = tuple(talk_token.text for talk_token in tokens)
    talk_maximum_terms = max(map(len, talk_dictionary), default=0)
    talk_result, talk_changes = [], []
    offset = 0
    while offset < len(tokens):
        for talk_width in range(min(talk_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = talk_terms[offset:offset + talk_width]
            if phrase in talk_dictionary:
                expansion = talk_dictionary[phrase]
                talk_result.extend(expansion)
                talk_changes.append(talk_span(tokens[offset:offset + talk_width], text, 'published-alias', expansion))
                offset += talk_width
                break
        else:
            talk_result.append(talk_terms[offset])
            offset += 1
    return tuple(talk_result), talk_changes


def exact_limits(text, talk_terms, markers):
    tokens = lex(text)
    query_model = {talk_token.text for talk_token in tokens if any(char.isdigit() for char in talk_token.text)}
    if not query_model <= set(talk_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


from .contracts import AREA


def apply(talk_draft, attendance_need, talk_rules):
    marker = re.compile(r'(?<!\S)' + re.escape(AREA) + r':(?:"([^"]+)"|([^\s"]+))', re.I)
    talk_matches_in_scope = list(marker.finditer(talk_draft.text))
    areas = {fold(match[1] or match[2]).strip() for match in talk_matches_in_scope}
    if len(areas) > 1 or (AREA in attendance_need.options and areas - {talk_draft.talk_area}):
        raise Rejected('conflicting-area', f'{AREA} values disagree')
    blanked = list(talk_draft.text)
    for match in talk_matches_in_scope:
        blanked[match.start():match.end()] = ' ' * len(match.group())
    if areas:
        talk_draft.talk_area = areas.pop()
    talk_draft.talk_terms, talk_draft.talk_changes = expand(''.join(blanked), dictionary(talk_rules))
    leftovers = AREA + ':'
    if re.search(r'(?<!\S)' + re.escape(leftovers), ''.join(blanked), re.I):
        raise Rejected('invalid-facet', f'{AREA} requires a value')
    predicates = attendance_need.options.get('attendance_need_additional_terms', [])
    for word in words(predicates, 'attendance_need_additional_terms'):
        added = talk_tokens(word)
        if len(added) != 1:
            raise Rejected('compound-include-term', 'each include_terms item must name one term')
        talk_draft.talk_terms += added
