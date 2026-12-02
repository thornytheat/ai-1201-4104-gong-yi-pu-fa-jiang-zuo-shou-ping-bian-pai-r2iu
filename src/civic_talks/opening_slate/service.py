from hashlib import sha256

from ..contracts import encode
from .contracts import OpeningSlateCounts, FALLBACK, READY, SUBJECT_FIELD, verify_talk_items
from .receipt import talk_release_consistency, format_opening_slate, plan_attendance_report, document_talk_evidence, handoff_note, reconcile_reasons


def write_opening_slate(talk_edition, talk_query, talk_options, screened, talk_context, talk_selection):
    talk_docket = format_opening_slate(talk_selection, talk_query, talk_edition)
    verify_talk_items(talk_docket.items, SUBJECT_FIELD)
    document_talk_evidence(talk_docket.items, talk_selection.found)
    talk_counts = OpeningSlateCounts(talk_options.indexed, len(talk_options.talk_matches), len(screened.talk_eligible),
                      len(talk_context.talk_matches), len(talk_docket.items))
    talk_response = {'state': READY if talk_docket.items else FALLBACK, 'items': talk_docket.items,
                'release': talk_edition.talk_edition_id, 'live_release': talk_edition.talk_head_version, 'at': talk_query.attendance_need.talk_as_of,
                'request_id': talk_query.attendance_need.talk_token, 'matched_terms': list(talk_query.talk_terms), 'rewrites': list(talk_query.talk_changes),
                'talk_processing_counts': talk_counts.as_dict(), 'reasons': reconcile_reasons(talk_options, screened, talk_context, talk_selection),
                'notes': list(talk_selection.notes)} | talk_docket.extra | plan_attendance_report(talk_docket, talk_selection, talk_query, talk_edition)
    if talk_query.write_opening_slate:
        talk_response['notes'].append(talk_query.write_opening_slate)
    if not talk_docket.items and not talk_response['reasons'] and not talk_query.write_opening_slate:
        talk_response['reasons']['no-match'] = 1
    action = handoff_note(talk_edition, talk_query, talk_docket.items, talk_response['reasons'])
    if action:
        talk_response['handoff'] = action
    talk_response.update(talk_release_consistency(talk_docket.items, talk_edition.talk_edition_id))
    talk_receipt_body = {field: value for field, value in talk_response.items() if field != 'request_id'}
    talk_response['receipt'] = sha256(encode(talk_receipt_body).encode()).hexdigest()[:24]
    return talk_response
