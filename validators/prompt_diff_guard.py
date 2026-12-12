"""Conservative text and complete dialogue-contract diff checks, Gate 1.1."""
import argparse
import difflib
import json
import re
from collections import Counter
from pathlib import Path
from source_grounded_prompt_guard import HEADINGS, check as source_check, fact_units, render_fact

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from direct_dialogue import align_split_dialogue, dialogue_records


def compare_records(left, right, index, errors, review):
    for key in ('dialogue_id', 'speaker', 'text', 'count', 'order', 'screen_position', 'voice_ref', 'time', 'language', 'emotion'):
        before, after = left.get(key), right.get(key)
        if key == 'language':
            # The natural parser emits this code for an explicit Mandarin voice
            # profile. Normalize the same explicit label in the IR contract.
            before = 'zh-CN' if before == '普通话' else before
            after = 'zh-CN' if after == '普通话' else after
        if before == after:
            continue
        if before is None or after is None:
            review.append({'code': 'dialogue_format_unresolved', 'field': key, 'index': index,
                           'status': 'REVIEW_REQUIRED'})
        else:
            code = 'dialogue_speaker_changed' if key == 'speaker' else 'dialogue_contract_changed'
            errors.append({'code': code, 'field': key, 'index': index, 'before': before, 'after': after})
    if left.get('delivery') != right.get('delivery'):
        review.append({'code': 'dialogue_delivery_equivalence_requires_review', 'index': index,
                       'status': 'REVIEW_REQUIRED'})


def check(original, candidate, locks, *, ir=None, claims=None):
    if not isinstance(original, str) or not isinstance(candidate, str) or not isinstance(locks, list):
        return {'pass': False, 'errors': [{'code': 'invalid_input_type'}], 'manual_review': [], 'production_release': False}
    errors, review = [], []
    before = dialogue_records(original)
    after = align_split_dialogue(before, dialogue_records(candidate))
    if len(after) > len(before):
        errors.append({'code': 'dialogue_added', 'before_count': len(before), 'after_count': len(after)})
    if len(after) < len(before):
        errors.append({'code': 'dialogue_removed'})
    for index, (left, right) in enumerate(zip(before, after)):
        compare_records(left, right, index, errors, review)
    for record in after:
        if candidate.count(record['text']) > original.count(record['text']) and original.count(record['text']) > 0:
            errors.append({'code': 'dialogue_repeated', 'text': record['text']})
    for lock in locks:
        if not isinstance(lock, dict):
            errors.append({'code': 'invalid_lock_type'})
            continue
        if lock.get('strength') == 'ABSOLUTE':
            value = lock.get('canonical_value')
            if isinstance(value, str) and value not in candidate:
                errors.append({'code': 'absolute_lock_changed', 'lock_id': lock.get('lock_id')})
            elif not isinstance(value, str) and ir is None:
                review.append({'code': 'structured_lock_requires_evidence', 'lock_id': lock.get('lock_id')})
    if ir is not None:
        expected = []
        for index in range(len(ir['dialogue_ledger'])):
            expected.extend(dialogue_records(render_fact(ir, f'/dialogue_ledger/{index}', 'dialogue')))
        if len(after) != len(expected):
            errors.append({'code': 'ir_dialogue_contract_mismatch', 'expected_count': len(expected), 'actual_count': len(after)})
        for index, (locked, actual) in enumerate(zip(expected, after)):
            # Resolve a missing ID only through a unique exact locked text and
            # speaker pair. A supplied, wrong ID is never overwritten.
            actual = dict(actual)
            matches = [row for row in expected if row['text'] == actual.get('text') and row.get('speaker') == actual.get('speaker')]
            if actual.get('dialogue_id') is None and len(matches) == 1:
                actual['dialogue_id'] = matches[0]['dialogue_id']
            compare_records(locked, actual, index, errors, review)
            for key in ('speaker', 'time', 'screen_position', 'voice_ref'):
                if actual.get(key) is None:
                    review.append({'code': 'dialogue_format_unresolved', 'field': key, 'index': index,
                                   'status': 'REVIEW_REQUIRED'})
        grounding = source_check(candidate, claims or [], ir=ir)
        if not grounding['pass']:
            review.append({'code': 'candidate_source_review_required', 'findings': grounding['issues']})
    left_units = [unit for unit in fact_units(original) if unit not in HEADINGS]
    right_units = [unit for unit in fact_units(candidate) if unit not in HEADINGS]
    left_count, right_count = Counter(left_units), Counter(right_units)
    for unit in right_count - left_count:
        review.append({'code': 'new_directorial_detail', 'unit': unit, 'status': 'REVIEW_REQUIRED'})
    for unit in left_count - right_count:
        review.append({'code': 'removed_directorial_or_listener_response', 'unit': unit, 'status': 'REVIEW_REQUIRED'})
    if left_units != right_units and left_count == right_count:
        review.append({'code': 'fact_or_shot_order_changed', 'status': 'REVIEW_REQUIRED'})
    # Similarity and string presence are diagnostic only. Any unproved change blocks.
    return {'pass': not errors and not review, 'errors': errors, 'manual_review': review,
            'decision': 'FAIL' if errors else ('REVIEW_REQUIRED' if review else 'PASS'),
            'dialogue_records': {'before': before, 'after': after},
            'similarity': difflib.SequenceMatcher(a=original, b=candidate).ratio(),
            'unified_diff': ''.join(difflib.unified_diff(original.splitlines(True), candidate.splitlines(True), fromfile='before', tofile='after')),
            'production_release': False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('before'); parser.add_argument('after'); parser.add_argument('locks'); parser.add_argument('output')
    parser.add_argument('--packet')
    args = parser.parse_args()
    packet = json.loads(Path(args.packet).read_text(encoding='utf-8-sig')) if args.packet else {}
    result = check(Path(args.before).read_text(encoding='utf-8-sig'), Path(args.after).read_text(encoding='utf-8-sig'),
                   json.loads(Path(args.locks).read_text(encoding='utf-8-sig')),
                   ir=packet.get('normalized_shot_ir'), claims=packet.get('claims'))
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
