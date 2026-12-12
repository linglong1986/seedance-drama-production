"""Deterministic evidence-bound file handoff compiler, Gate 1.1."""
import argparse
import json
import hashlib
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'validators'))
from shot_ir_validator import approved_path, digest, is_design_sample, validate
from source_grounded_prompt_guard import render_fact
from fov_validator import classify_shot, design_digest

CATEGORIES = ['场景内容', '参考素材及职责', '空间布局', '首帧', '镜头组织', '逐镜光学与景别', '摄影机',
              '动作与对白时间轴', '角色表演任务', '微表情触发及听者反应', '物理关系', '光线', '声音', '风格', '正向锁定条件']
META = {'status', 'source_refs', 'source_ref', 'source_version', 'text_encoding', 'reason', 'version',
        'character_id', 'shot_id', 'action_id', 'audio_id', 'prop_id', 'id', 'timeline_ref', 'dialogue_ref'}


def compile_packet(ir, production_entry=True, *, allow_test=False):
    result = validate(ir, production_entry=production_entry)
    if not result['valid']:
        raise ValueError('Shot IR validation failed: ' + json.dumps(result, ensure_ascii=False))
    if is_design_sample(ir):
        raise ValueError('SAMPLE-001: design samples cannot enter any prompt compiler')
    if not production_entry and not (allow_test and ir['project']['status'] == 'TEST_ONLY'):
        raise ValueError('Explicit TEST_ONLY handoff is required')
    if production_entry and allow_test:
        raise ValueError('Test authorization cannot release production')
    claims, unknowns = [], []
    fov_semantic_requirements = []
    source_ids = [source['id'] for source in ir['source_refs'] if source['status'] == 'CONFIRMED']

    def add(pointer, kind, category):
        from shot_ir_validator import resolve_pointer
        value = resolve_pointer(ir, pointer)
        if not approved_path(ir, pointer, source_ids):
            unknowns.append({'source_path': pointer, 'category': category, 'status': '未知待验'})
            return
        try:
            text = render_fact(ir, pointer, kind)
        except (ValueError, KeyError, TypeError):
            unknowns.append({'source_path': pointer, 'category': category, 'status': '未知待验'})
            return
        claims.append({'claim_id': f'claim-{len(claims) + 1:04d}', 'category': category,
                       'source_path': pointer, 'render_kind': kind, 'fact_sha256': digest(value),
                       'text': text, 'grounding': 'SUPPORTED', 'status': 'CONFIRMED',
                       'source_status': 'CONFIRMED', 'source_refs': source_ids})

    def collect(value, pointer, category):
        if isinstance(value, dict):
            if value.get('status') in ('OPEN', 'UNKNOWN', 'PROPOSED', 'CONDITIONAL'):
                unknowns.append({'source_path': pointer, 'category': category, 'status': '未知待验'})
                return
            if value.get('status') == 'N/A':
                return
            if 'value' in value:
                if value['value'] is not None:
                    add(pointer + '/value', 'field', category)
                return
            for key, child in value.items():
                if key not in META:
                    child_category = category
                    if key in ('micro_expression_cues', 'listener_response_refs'):
                        child_category = '微表情触发及听者反应'
                    if key == 'lighting':
                        child_category = '光线'
                    if key == 'camera':
                        child_category = '摄影机'
                    if key in ('anchors', 'initial_blocking'):
                        child_category = '空间布局'
                    if key in ('framing', 'focus', 'fov', 'depth_of_field'):
                        child_category = '逐镜光学与景别'
                    collect(child, pointer + '/' + key.replace('~', '~0').replace('/', '~1'), child_category)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                collect(child, pointer + '/' + str(index), category)
        elif value is not None:
            add(pointer, 'field', category)

    for section, category in [('story_contract', '场景内容'), ('characters', '角色表演任务'),
                              ('assets', '参考素材及职责'), ('scene', '场景内容'), ('props', '物理关系')]:
        collect(ir[section], '/' + section, category)
    # Prop state content and canonical references are rendered separately and traceably.
    for index in range(len(ir['prop_states'])):
        add(f'/prop_states/{index}', 'prop_state', '物理关系')
    for index in sorted(range(len(ir['shots'])), key=lambda i: ir['shots'][i]['order']):
        collect(ir['shots'][index], f'/shots/{index}', '镜头组织')
        shot = ir['shots'][index]
        fov_class = classify_shot(shot)
        fov_semantic_requirements.append({
            'shot_id': shot['shot_id'],
            'mode': fov_class['mode'],
            'mechanical_status': fov_class['status'],
            'design_sha256': design_digest(shot),
        })
        if fov_class['status'] == 'FAIL':
            unknowns.append({'source_path': f'/shots/{index}/fov', 'category': '逐镜光学与景别',
                             'status': 'FAIL', 'reason': fov_class['reason']})
        elif fov_class['mode'] == 'INCOMPLETE':
            unknowns.append({'source_path': f'/shots/{index}/fov', 'category': '逐镜光学与景别',
                             'status': 'REVIEW_REQUIRED', 'reason': fov_class['reason']})
        if 'depth_of_field' not in shot:
            unknowns.append({'source_path': f'/shots/{index}/depth_of_field', 'category': '逐镜光学与景别', 'status': '未知待验'})
        if 'position' not in shot.get('camera', {}):
            unknowns.append({'source_path': f'/shots/{index}/camera/position', 'category': '摄影机', 'status': '未知待验'})
    collect(ir['actions'], '/actions', '动作与对白时间轴')
    collect(ir['acting'], '/acting', '角色表演任务')
    for index in range(len(ir['timeline']['events'])):
        add(f'/timeline/events/{index}', 'timeline', '动作与对白时间轴')
    for index, line in enumerate(ir['dialogue_ledger']):
        if line['status'] == 'LOCKED':
            add(f'/dialogue_ledger/{index}', 'dialogue', '动作与对白时间轴')
        else:
            unknowns.append({'source_path': f'/dialogue_ledger/{index}', 'category': '动作与对白时间轴', 'status': '未知待验'})
    collect(ir['audio'], '/audio', '声音')
    for index in range(len(ir.get('voice_bindings', []))):
        add(f'/voice_bindings/{index}', 'voice_binding', '声音')
    collect(ir['continuity']['in'], '/continuity/in', '首帧')
    collect(ir['continuity']['out'], '/continuity/out', '物理关系')
    add('/clip_policies/subtitle_policy/value', 'subtitle', '正向锁定条件')
    for index in range(len(ir['director_locks'])):
        add(f'/director_locks/{index}', 'lock', '正向锁定条件')
    manifest = []
    for category in CATEGORIES:
        selected = [c for c in claims if c['category'] == category]
        unknown = [row for row in unknowns if row['category'] == category]
        manifest.append({'category': category, 'claim_ids': [c['claim_id'] for c in selected],
                         'source_paths': [c['source_path'] for c in selected],
                         'source_refs': source_ids if selected else [], 'unknown_paths': unknown,
                         'empty_status': '未知待验' if unknown or category in ('风格', '空间布局') else '不适用'})
    return {'handoff_version': '1.2', 'status': 'TEST_ONLY_HANDOFF' if allow_test else 'PENDING_INDEPENDENT_REVIEW',
            'clip_id': ir['project']['clip_id'], 'input_canonical_sha256': digest(ir),
            'warning': 'Only evidence-bound claims may enter execution text. Unknowns remain unresolved. No automatic production release.',
            'claims': claims, 'unknowns': unknowns, 'coverage_manifest': manifest,
            'fov_semantic_requirements': fov_semantic_requirements,
            'actual_voice_binding_status': 'OPEN', 'normalized_shot_ir': ir,
            'deterministic_draft': '\n'.join(c['text'] for c in claims) + '\n', 'production_release': False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('input'); parser.add_argument('output')
    parser.add_argument('--legacy-v012', action='store_true'); parser.add_argument('--test-only', action='store_true')
    args = parser.parse_args()
    from shot_ir_validator import normalize_v012
    raw = json.loads(Path(args.input).read_text(encoding='utf-8-sig'))
    ir = normalize_v012(raw) if args.legacy_v012 else raw
    packet = compile_packet(ir, production_entry=not args.test_only, allow_test=args.test_only)
    Path(args.output).write_text(json.dumps(packet, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
