import json
import re
from pathlib import Path

HEADINGS = ["场景内容", "参考素材", "空间布局", "首帧与站位", "镜头组织", "光学与景别", "摄影机",
            "动作与对白时间轴", "角色表演任务", "物理", "光线", "声音", "成像基调", "输出设置", "正向锁定"]

# Match the closer belonging to the outer quote. Groups 1 and 2 are used
# throughout the readers for natural speech and legacy brace records respectively.
QUOTE = re.compile(r'[“「『"]((?<=“)[^”]+(?=”)|(?<=「)[^」]+(?=」)|(?<=『)[^』]+(?=』)|(?<=")[^"]+(?="))[”」』"]'
                   r'|[｛{]([^{}｛｝]+)[}｝]')

CANONICAL = re.compile(r'^对白 (?P<dialogue_id>\S+) 发声人 (?P<speaker>.+?) 发声次数 (?P<count>\d+) 顺序 (?P<order>\d+) (?P<screen_position>画内|画外) 固定文字音色 (?P<voice_ref>.*?) 情绪 (?P<emotion>.*?) 语言 (?P<language>.*?) 发声时间 (?P<time>.*?) 台词')

# Keep bare windows at row boundaries, but do not read 45–50岁 or 2025-08-06 as time.
TIME_WINDOW = re.compile(
    r'(?<![\d.])(?<!\d-)(\d+(?:\.\d+)?)[ \t]*(?:秒|s)?[ \t]*(?:至|到|[-–—~～])[ \t]*'
    r'(\d+(?:\.\d+)?)(?:[ \t]*(?:秒|s)|(?=$|[\s，,。：:、；;｜|]))'
)


def action_windows(line):
    """An inline interval needs a time unit. Screen text and dialogue are not stage timing."""
    prose = QUOTE.sub(lambda m: " " * len(m[0]), line)
    for match in TIME_WINDOW.finditer(prose):
        if match[0].endswith(("秒", "s")) or not prose[:match.start()].strip(" ，,：:-−－\t"):
            yield match


NATURAL = re.compile(r'(?P<speaker>[^\s：:，,。；;｜|（）()]+?)(?P<kind>台词|心声|旁白)[（(](?P<delivery>[^）)]*)[）)]\s*[：:]\s*(?P<text>.+)$')

HEADING = re.compile(r"^【([^】\n]+)】[ \t]*", re.M)
SHOT = re.compile(r"^[ \t]*(?:镜|S)(\d+)[，, \t　]+" + TIME_WINDOW.pattern, re.M | re.I)


EXTRA_SPEECH = re.compile(r'(?:台词|心声|旁白|说道?|问道?|答道?|喊道?|对白)\s*[：:]\s*\S')
SPOKEN_QUOTE = re.compile(
    r"(?:台词|旁白|心声|对白|说(?:道|着)?|问(?:道)?|答(?:道)?|喊(?:道)?|低语|耳语|嘀咕|"
    r"[（(](?:画内|画外|心声|旁白)[^）)]*[）)]|"
    r"\b(?:says?|said|asks?|asked|replies|replied|whispers?|whispered|shouts?|shouted|dialogue|voiceover)\b)"
    r"\s*[,，:：]?\s*[「『“‘\"'{｛]", re.I)
VISUAL_LABEL = re.compile(
    r"(?:屏幕|画面|手机|标牌|招牌|牌子|门牌|纸条|日历|海报|纸上|黑板|照片|墙上|标语|招贴|字样|文字|字幕)"
    r"(?:上|中|里|背面)?(?:清楚|清晰)?(?:写着|写有|写|印着|印有|显示着?|出现|标着|刻着|为|是)?\s*[：:]?\s*$"
)


def mask_visual_quotes(line):
    """Ignore explicit on-screen inscriptions without changing dialogue text or offsets."""
    def mask(match):
        if match[1] and VISUAL_LABEL.search(line[:match.start()]):
            return " " * len(match[0])
        return match[0]
    return QUOTE.sub(mask, line)


def unrecognized_speech(line):
    """Common unsupported spoken cues, including an unquoted line embedded in action."""
    return bool(EXTRA_SPEECH.search(line) or SPOKEN_QUOTE.search(line)
                or (TIME_WINDOW.search(line) and re.search(r'[：:]\s*[「『“"{｛]', line)))


def sections_of(text):
    parts = HEADING.split(text)
    return [("参考素材" if title == "当前参考素材" else title, body)
            for title, body in zip(parts[1::2], parts[2::2])]


def shot_number(identifier):
    """Preserve the displayed digits while resolving the supported DIRECT aliases."""
    return re.sub(r"^(?:shot[-_ ]?|S|镜)(?=\d+$)", "", str(identifier), flags=re.I)


def shots_of(timeline):
    return [{"id": m[1], "time": [float(m[2]), float(m[3])]} for m in SHOT.finditer(timeline)]


def reversed_onsets(windows):
    """Compare starts in locked order. Simultaneous starts and overlaps are valid."""
    previous = None
    for index, span in enumerate(windows):
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            continue
        if previous is not None and span[0] < previous:
            yield index
        previous = span[0]


def align_split_dialogue(expected, actual):
    """Join consecutive same-speaker, same-window lines only on an exact locked match."""
    aligned = []
    pos = 0
    for lock in expected:
        if pos >= len(actual):
            break
        first = actual[pos]
        pos += 1
        target = lock["text"]
        rest = target
        part = first["text"]
        end = pos
        fragments = [part]
        while (part and rest.startswith(part) and rest != part and end < len(actual)
               and all(actual[end].get(k) == first.get(k) for k in ("speaker", "time", "screen_position", "voice_ref", "kind"))
               and first.get("time") is not None and first.get("speaker") == lock.get("speaker")):
            rest = rest[len(part):].lstrip(" \t　")
            part = actual[end]["text"]
            fragments.append(part)
            end += 1
        if len(fragments) > 1 and rest == part:
            first = {**first, "text": target, "fragments": fragments,
                     "source_line": "\n".join(row.get("source_line", "") for row in actual[pos - 1:end]),
                     "fragment_deliveries": [row.get("delivery", "") for row in actual[pos - 1:end]]}
            pos = end
        aligned.append(first)
    return aligned + actual[pos:]


def time_window(value):
    match = TIME_WINDOW.search(value or '')
    return [float(match[1]), float(match[2])] if match else None

VOICE_LINE = re.compile(r'^\s*([^\s：:]+?)固定音色[：:][ \t]*(.*?)[ \t]*$')


def voice_lines(text):
    """Only explicit single-line definitions count. Preserve approved quotes and punctuation."""
    return [match.groups() for line in text.splitlines() if (match := VOICE_LINE.fullmatch(line))]


VOICE_SCHEMA = Path(__file__).resolve().parents[1] / "schemas/voice_profiles.schema.json"
PROFILE_LABEL = re.compile(r'(?<![A-Za-z0-9_])"?([a-z][a-z_]+)"?\s*[:：=]')


def voice_metadata_fields(text):
    """Spot literal roster labels, not the number of adjectives or acting quality."""
    labels = set()
    for line in text.splitlines():
        if NATURAL.search(line) or CANONICAL.match(line):
            continue
        labels.update(PROFILE_LABEL.findall(line))
    if not labels:
        return []
    fields = json.loads(VOICE_SCHEMA.read_bytes())["$defs"]["profile"]["properties"]
    # A single English heading like "Language:" is ambiguous. A JSON key
    # containing an underscore or several different profile keys warrant review.
    known = labels.intersection(fields)
    return sorted(known) if len(known) > 1 or any("_" in key for key in known) else []


def read_voice_roster(sources, issues):
    """Read complete, already hash-checked JSON documents. A clip may use a subset of the cast."""
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(json.loads(VOICE_SCHEMA.read_bytes()))
    roster, ids = {}, set()
    for source in sources:
        if source.get("line_range") is not None:
            issues.append(dict(code="voice_source_requires_whole_file"))
            continue
        try:
            data = json.loads(source["content"])
        except json.JSONDecodeError as exc:
            issues.append(dict(code="invalid_voice_source", detail=str(exc)))
            continue
        error = next(validator.iter_errors(data), None)
        if error:
            issues.append(dict(code="invalid_voice_source", field=error.json_path, detail=error.message))
            continue
        for row in data["profiles"]:
            name = row["speaker"]
            if name in roster or row["character_id"] in ids:
                issues.append(dict(code="duplicate_voice_identity", speaker=name))
            ids.add(row["character_id"])
            roster[name] = dict(row, profile_sha256=source.get("sha256"))
    return roster


def voice_contract(dialogue, sources=(), sound=None, *, manifest=None, locks=None):
    """Project roster -> local speaking roles -> one verbatim profile per audible role."""
    issues = []
    expected = {}
    for event in dialogue:
        name, profile = event["speaker"], event["voice_ref"]
        if not isinstance(profile, str) or not profile.strip() or len(profile.splitlines()) != 1:
            issues.append(dict(code="invalid_voice_profile", id=event["id"], speaker=name))
        elif expected.setdefault(name, profile) != profile:
            issues.append(dict(code="inconsistent_dialogue_voice", id=event["id"], speaker=name))

    profiles = [s for s in sources if s.get("kind") == "voice_profiles"]
    exceptions = (manifest or {}).get("voice_exceptions", [])
    if not isinstance(exceptions, list) or (exceptions and not profiles):
        issues.append(dict(code="invalid_voice_exceptions"))
        exceptions = []
    if profiles:
        from g7_validation import _validate_evidence_refs
        from voice_continuity import source_catalog, validate_exceptions
        catalog = source_catalog(sources)
        roster = read_voice_roster(profiles, issues)
        for name, profile in expected.items():
            if name not in roster:
                issues.append(dict(code="voice_source_missing", speaker=name))
            elif roster[name]["status"] != "CONFIRMED":
                issues.append(dict(code="voice_source_open", speaker=name))
            else:
                if roster[name]["voice_ref"] != profile:
                    issues.append(dict(code="voice_source_mismatch", speaker=name))
                try:
                    _validate_evidence_refs(roster[name]["source_refs"], catalog, "voice_profile")
                except ValueError as exc:
                    issues.append(dict(code="voice_source_locator_invalid", speaker=name, detail=str(exc)))
        approved = validate_exceptions(manifest, exceptions, roster, catalog, issues)
        if locks is not None:
            for name in expected.keys() & roster.keys():
                row = roster[name]
                actual = (row["version"], row["profile_sha256"])
                locks[name] = (row["character_id"], actual, approved.get(name, actual))
    if sound is not None:
        delivered = {}
        for name, profile in voice_lines(sound):
            if name in delivered:
                code = ("duplicate_fixed_voice" if delivered[name] == profile
                        else "conflicting_fixed_voice_definitions")
                issues.append(dict(code=code, speaker=name))
            delivered[name] = profile
        for name in sorted(delivered.keys() - expected.keys()):
            issues.append(dict(code="voice_for_silent_role", speaker=name))
        for name, profile in expected.items():
            if name not in delivered:
                issues.append(dict(code="missing_fixed_voice", speaker=name))
            elif delivered[name] != profile:
                issues.append(dict(code="fixed_voice_changed", speaker=name))
    return issues


def dialogue_records(text):
    records = []
    group_time = None
    voices = {}
    sections = dict(sections_of(text))
    for name, profile in voice_lines(sections.get("声音", text)):
        voices.setdefault(name, set()).add(profile)
    speech_text = sections.get("动作与对白时间轴", text)
    for unit in speech_text.splitlines():
        if TIME_WINDOW.fullmatch(unit.strip()):
            group_time = time_window(unit)
            continue
        canonical = CANONICAL.match(unit)
        natural = NATURAL.search(unit)
        windows = list(TIME_WINDOW.finditer(unit[:natural.start()] if natural else unit))
        if windows or (not natural and unit.strip()):
            group_time = None
        current_time = [float(windows[-1][1]), float(windows[-1][2])] if windows else group_time
        matches = list(QUOTE.finditer(unit if natural or canonical else mask_visual_quotes(unit)))
        if natural:
            raw = natural['text'].strip()
            quoted = QUOTE.match(raw)
            raw = (quoted.group(1) if quoted.group(1) is not None else quoted.group(2)) if quoted else raw
            delivery = natural['delivery']
            record = {'source_line': unit, 'text': raw, 'speaker': natural['speaker'], 'delivery': delivery, 'kind': natural['kind'],
                      'count': '1', 'order': str(len(records) + 1)}
            if quoted and natural['text'].strip()[quoted.end():].strip():
                record['trailing_description'] = natural['text'].strip()[quoted.end():].strip()
            if current_time is not None:
                record['time'] = current_time
            # Store where the utterance begins. A stated transition such as
            # "画内起声、跨切后画外续声" keeps the locked start position.
            placement = delivery + " " + unit[windows[-1].end() if windows else 0:natural.start()]
            position = re.search(r'画内|画外', placement)
            if position:
                record['screen_position'] = position.group(0)
            elif natural['kind'] in {'心声', '旁白'} or re.search(r'心声|旁白', placement):
                record['screen_position'] = '画外'
            elif '现场对白' in placement:
                record['screen_position'] = '画内'
            if len(voices.get(record['speaker'], set())) == 1:
                record['voice_ref'] = next(iter(voices[record['speaker']]))
                if '普通话' in record['voice_ref']:
                    record['language'] = 'zh-CN'
            records.append(record)
            # Extra quoted/braced utterances on the same line still need review.
            first_end = natural.start('text') + (quoted.end() if quoted else len(natural['text']))
            # A word quoted for emphasis inside the delivery cue is not spoken twice.
            # Only exempt a literal excerpt of the actual utterance inside the cue.
            left, right = natural.span('delivery')
            matches = [m for m in matches
                       if (m.start() < natural.start('text') or m.start() >= first_end)
                       and not (left <= m.start() and m.end() <= right and m[1] and m[1] in raw)]
        for match in matches:
            raw = match.group(1) if match.group(1) is not None else match.group(2)
            record = {'source_line': unit, 'text': raw, 'speaker': None}
            if canonical:
                record.update(canonical.groupdict(), kind="台词")
            elif match.group(2) is not None and '=' in raw:
                fields = dict(item.split('=', 1) for item in raw.split('|') if '=' in item)
                record.update(fields)
                record['text'] = fields.get('text', raw)
            else:
                prefix = unit[:match.start()].strip()
                speaker = re.search(r'([^\s：:]+)[：:]\s*$', prefix)
                record['speaker'] = speaker.group(1) if speaker else None
            if isinstance(record.get('time'), str):
                parsed = time_window(record['time'])
                if parsed is not None:
                    record['time'] = parsed
            if record.get('time') is None and current_time is not None:
                record['time'] = current_time
            records.append(record)
    return records


def dialogue_diagnostics(text):
    """Identify reproducible parsing ambiguities for independent semantic review."""
    findings = []
    voices = {}
    for number, line in enumerate(text.splitlines(), 1):
        match = VOICE_LINE.fullmatch(line)
        if match:
            voices.setdefault(match[1], set()).add(match[2])
        for record in dialogue_records(line):
            if record.get('trailing_description'):
                findings.append({'code': 'post_dialogue_description_requires_review', 'line': number,
                                 'speaker': record['speaker']})
    for speaker, values in voices.items():
        if len(values) > 1:
            findings.append({'code': 'conflicting_fixed_voice_definitions', 'speaker': speaker})
    return findings
