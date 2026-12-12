"""Fail-closed, evidence-bound fact-unit checks for file handoffs."""
from __future__ import annotations
import argparse
import json
import re
import copy
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path
from shot_ir_validator import approved_path, digest, resolve_pointer, validate, _source_stamp, SCHEMA

_GROUNDING_CACHE = ContextVar('shot_ir_grounding_cache', default=None)

@contextmanager
def grounding_session():
    token = _GROUNDING_CACHE.set({})
    try:
        yield
    finally:
        _GROUNDING_CACHE.reset(token)

# Delimiters inside dialogue quotes are kept as part of the same fact.
PAIRS = {'“': '”', '「': '」', '『': '』', '"': '"', '{': '}', '｛': '｝'}
HEADINGS = {'场景内容', '参考素材', '空间布局', '首帧', '镜头组织', '镜头设计', '动作与对白时间轴',
            '角色表演任务', '物理关系', '光线', '声音', '风格', '正向锁定条件', '无字幕要求'}
LABELS = {
    'scene': '场景', 'location': '地点', 'time_state': '时间状态', 'anchors': '空间锚点',
    'initial_blocking': '首态站位', 'position': '位置', 'facing': '朝向', 'environment_state': '环境状态',
    'story_contract': '故事合同', 'facts': '剧情事实', 'statement': '事实', 'causal_chain': '因果',
    'trigger': '触发', 'consequence': '结果', 'relationships': '人物关系', 'state': '关系状态',
    'locked_facts': '锁定事实', 'forbidden_inferences': '禁止推断', 'characters': '人物',
    'identity': '身份', 'appearance_snapshot': '外貌服装', 'voice_ref': '固定文字音色',
    'shots': '镜头', 'framing': '景别构图', 'camera': '摄影机', 'movement': '运镜',
    'focus': '焦点', 'fov': 'FOV', 'depth_of_field': '景深', 'lighting': '光线', 'director_intent': '导演意图',
    'actions': '动作', 'executor': '执行者', 'target': '目标', 'strategy': '策略', 'process': '动作过程',
    'physical_constraints': '物理限制', 'start_state': '起态', 'end_state': '末态', 'right_hand': '右手状态',
    'acting': '表演', 'scene_direction': '场景表演方向', 'character_tasks': '人物任务', 'motive': '动机',
    'goal': '目标', 'obstacle': '障碍', 'tactics': '策略', 'observable_behaviors': '可观察行为',
    'micro_expression_cues': '微表情触发', 'behavior': '行为', 'trigger_ref': '触发依据',
    'listener_response_refs': '听者反应', 'continuity': '连续性', 'in': '首帧', 'out': '末帧',
    'costume': '服装', 'space': '空间', 'props': '道具', 'canonical_identity': '实体身份',
    'audio': '声音', 'music': '音乐', 'mix_intent': '混音职责', 'intent': '声音职责',
}


def fact_units(text):
    """Return independent conservative units without deleting negation or qualifiers."""
    if not isinstance(text, str):
        return []
    units, buffer, closing = [], [], []
    for char in text:
        if closing and char == closing[-1]:
            closing.pop()
        elif char in PAIRS:
            closing.append(PAIRS[char])
        if char in '，,。；;！!？?\n\r' and not closing:
            unit = ''.join(buffer).strip()
            if unit:
                units.append(re.sub(r'^(随后|然后|接着)', '', unit).strip())
            buffer = []
        else:
            buffer.append(char)
    if ''.join(buffer).strip():
        units.append(''.join(buffer).strip())
    return units


def path_label(ir, pointer):
    tokens = pointer.strip('/').split('/')
    parts, current = [], ir
    for token in tokens:
        if isinstance(current, list):
            current = current[int(token)]
            identity = next((current[key] for key in ('character_id', 'shot_id', 'action_id', 'audio_id', 'prop_id', 'id') if isinstance(current, dict) and key in current), None)
            parts.append(str(identity) if identity else str(int(token) + 1))
        else:
            parts.append(LABELS.get(token, token))
            current = current[token]
    return ' '.join(parts)


def render_fact(ir, pointer, kind):
    value = resolve_pointer(ir, pointer)
    if kind == 'field':
        if not isinstance(value, (str, int, float, bool)) or value == '':
            raise ValueError('Non-scalar field requires a typed renderer')
        return f'{path_label(ir, pointer)}　{value}。'
    if kind == 'subtitle':
        if value != 'no_generated_subtitles':
            raise ValueError('Unknown subtitle policy')
        return '画面不显示字幕。'
    if kind == 'voice_binding':
        if value['status'] != 'CONFIRMED':
            raise ValueError('Unconfirmed voice binding')
        character = next(c['identity']['value'] for c in ir['characters']
                         if c['character_id'] == value['character_id'])
        audio_id = value['audio_asset_ref']
        reference = '实际音频参考未提供，实际音色绑定待验'
        if audio_id is not None:
            asset = next(a for a in ir['assets'] if a['asset_id'] == audio_id)
            reference = f"音频{asset['upload_index']}仅参考该角色音色"
            if 'time_range_s' in value:
                lo, hi = value['time_range_s']
                reference += f'，参考区间{lo}至{hi}秒'
        return f"{character}固定音色 {value['voice_ref']}。{reference}，对白沿用锁稿时间轴。"
    if kind == 'dialogue':
        event = next(e for e in ir['timeline']['events'] if e['timeline_id'] == value['timeline_ref'])
        speaker = next(c['identity']['value'] for c in ir['characters'] if c['character_id'] == value['speaker'])
        voice = value['voice_ref']['value'] if value['voice_ref']['status'] == 'CONFIRMED' else '未知待验'
        emotion = value.get('emotion', '未知待验')
        if isinstance(emotion, dict):
            emotion = emotion['value'] if emotion['status'] == 'CONFIRMED' else '未知待验'
        lo, hi = event['time_window_s']
        return (f"对白 {value['dialogue_id']} 发声人 {speaker} 发声次数 1 顺序 "
                f"{ir['dialogue_ledger'].index(value) + 1} {value['screen_position']} 固定文字音色 {voice} "
                f"情绪 {emotion} 语言 {value.get('language', '未知待验')} 发声时间 {lo}至{hi}秒 台词“{value['locked_text']}”")
    if kind == 'timeline':
        lo, hi = value['time_window_s']
        return f"时间轴 {value['timeline_id']} 对象 {'、'.join(value['target_refs'])} 时间窗 {lo}至{hi}秒。"
    if kind == 'prop_state':
        return f"道具状态 {value['prop_state_id']} 所属 {value['prop_id']}　{value['canonical_state']}"
    if kind == 'lock':
        canonical = value.get('canonical_value')
        if not isinstance(canonical, str):
            raise ValueError('Non-string lock requires semantic review')
        if value['kind'] == 'dialogue_exact':
            return f"正向锁定 {value['lock_id']} 对白目标 {'、'.join(value['target_refs'])} 原文仅由对白账本输出一次。"
        return f"正向锁定 {value['lock_id']} 强度 {value['strength']}　{canonical}"
    raise ValueError('Unknown renderer')


def check(text, claims, approved_proposals=(), *, ir=None):
    cache = _GROUNDING_CACHE.get()
    if cache is None:
        return _check(text, claims, approved_proposals, ir=ir)
    try:
        key = (digest([text, claims, approved_proposals, ir]), digest(SCHEMA), _source_stamp(ir))
    except (ValueError, TypeError, AttributeError, OSError):
        return _check(text, claims, approved_proposals, ir=ir)
    if key not in cache:
        cache[key] = _check(text, claims, approved_proposals, ir=ir)
    return copy.deepcopy(cache[key])

def _check(text, claims, approved_proposals=(), *, ir=None):
    issues, classifications, authorized = [], [], set()
    if not isinstance(text, str) or not isinstance(claims, list):
        return {'pass': False, 'issues': [{'code': 'invalid_input_type'}], 'classifications': [], 'human_review_required': True}
    ir_valid = ir is not None and validate(ir)['valid']
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get('text'), str):
            issues.append({'code': 'invalid_claim_type', 'claim': claim})
            continue
        approved = (claim.get('grounding') in ('SUPPORTED', 'DERIVED')
                    and claim.get('status') in ('CONFIRMED', 'LOCKED')
                    and claim.get('source_status') == 'CONFIRMED'
                    and isinstance(claim.get('source_refs'), list) and bool(claim['source_refs']))
        if claim.get('grounding') == 'DERIVED' and not claim.get('derivation_refs'):
            approved = False
        try:
            pointer = claim['source_path']
            approved = (approved and ir_valid and approved_path(ir, pointer, claim['source_refs'])
                        and digest(resolve_pointer(ir, pointer)) == claim['fact_sha256']
                        and render_fact(ir, pointer, claim['render_kind']) == claim['text'])
            for extra in claim.get('derivation_refs', []):
                approved = approved and approved_path(ir, extra)
        except (KeyError, TypeError, ValueError, IndexError, StopIteration):
            approved = False
        if not approved:
            issues.append({'code': 'claim_not_authorized', 'source_path': claim.get('source_path')})
            continue
        authorized.update(fact_units(claim['text']))
    if approved_proposals:
        issues.append({'code': 'proposal_requires_source_contract_approval'})
    for unit in fact_units(text):
        if unit in HEADINGS:
            continue
        status = 'SUPPORTED' if unit in authorized else 'REVIEW_REQUIRED'
        classifications.append({'unit': unit, 'status': status})
        if status == 'REVIEW_REQUIRED':
            issues.append({'code': 'semantic_equivalence_requires_review', 'unit': unit,
                           'reason': 'New, changed, negated, limited or unresolved assertion lacks exact evidence-bound equivalence'})
    if not classifications:
        issues.append({'code': 'empty_execution_prompt'})
    return {'pass': not issues, 'issues': issues, 'classifications': classifications,
            'human_review_required': bool(issues), 'production_release': False}


def coverage_report(packet, text):
    units = fact_units(text)
    result = []
    for entry in packet['coverage_manifest']:
        row = dict(entry)
        claims = [c for c in packet['claims'] if c['claim_id'] in entry['claim_ids']]
        locations = []
        missing = []
        for claim in claims:
            absent = [unit for unit in fact_units(claim['text']) if unit not in units]
            if absent:
                missing.append(claim['claim_id'])
            else:
                locations.append({'claim_id': claim['claim_id'], 'source_path': claim['source_path'],
                                  'source_refs': claim['source_refs'],
                                  'unit_indices': [units.index(unit) for unit in fact_units(claim['text'])],
                                  'final_excerpt': claim['text'], 'fidelity_status': '已保留'})
        row['final_prompt_locations'] = locations
        row['missing_claim_ids'] = missing
        row['fidelity_status'] = '遗漏' if missing else ('未知待验' if entry.get('unknown_paths') else ('已保留' if claims else entry['empty_status']))
        result.append(row)
    guard = check(text, packet['claims'], ir=packet['normalized_shot_ir'])
    additions = [issue for issue in guard['issues'] if issue.get('unit')]
    if additions:
        result.append({'category': 'unapproved_additions', 'fidelity_status': '未授权新增', 'findings': additions})
    return {'rows': result, 'pass': not additions and not any(row.get('fidelity_status') == '遗漏' for row in result),
            'compression_policy': '合理压缩 requires independent approval with both source and final locations',
            'independent_semantic_review': 'OPEN'}


def subtitle_check(packet, text):
    ir = packet['normalized_shot_ir']
    policy = ir['clip_policies']['subtitle_policy']
    issues = []
    if policy['value'] == 'no_generated_subtitles' and '画面不显示字幕' not in fact_units(text):
        issues.append({'code': 'subtitle_policy_missing'})
    for line in ir['dialogue_ledger']:
        if text.count(line['locked_text']) != 1:
            issues.append({'code': 'dialogue_occurrence_violation', 'dialogue_id': line['dialogue_id']})
    grounding = check(text, packet['claims'], ir=ir)
    if not grounding['pass']:
        issues.append({'code': 'text_role_or_unauthorized_caption_requires_review', 'details': grounding['issues']})
    videos = [a['asset_id'] for a in ir['assets'] if a['media_type'] == 'video']
    if videos:
        issues.append({'code': 'burned_in_subtitle_preflight_required', 'asset_ids': videos})
    return {'pass': not issues, 'issues': issues, 'notation_difference': 'OPEN',
            'roles': {'structural_headings': sorted(HEADINGS), 'dialogue': 'dialogue_ledger only',
                      'subtitles': 'clip_policies.subtitle_policy', 'scene_text': 'requires explicit approved fact'},
            'returned_video_check': 'REQUIRED', 'guarantee': 'No 100% subtitle elimination guarantee'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('packet'); parser.add_argument('prompt'); parser.add_argument('output')
    args = parser.parse_args()
    packet = json.loads(Path(args.packet).read_text(encoding='utf-8-sig'))
    text = Path(args.prompt).read_text(encoding='utf-8-sig')
    result = check(text, packet['claims'], ir=packet['normalized_shot_ir'])
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
