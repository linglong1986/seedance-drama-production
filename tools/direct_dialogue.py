import re

HEADINGS = ["场景内容", "参考素材", "空间布局", "首帧与站位", "镜头组织", "光学与景别", "摄影机",
            "动作与对白时间轴", "角色表演任务", "物理", "光线", "声音", "成像基调", "输出设置", "正向锁定"]

QUOTE = re.compile(r'[“「『"]([^”」』"]+)[”」』"]|[｛{]([^{}｛｝]+)[}｝]')

CANONICAL = re.compile(r'^对白 (?P<dialogue_id>\S+) 发声人 (?P<speaker>.+?) 发声次数 (?P<count>\d+) 顺序 (?P<order>\d+) (?P<screen_position>画内|画外) 固定文字音色 (?P<voice_ref>.*?) 情绪 (?P<emotion>.*?) 语言 (?P<language>.*?) 发声时间 (?P<time>.*?) 台词')

TIME_WINDOW = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:秒|s)?\s*(?:至|到|[-–—~～])\s*(\d+(?:\.\d+)?)\s*(?:秒|s|(?![\d.a-zA-Z]))')

NATURAL = re.compile(r'(?P<speaker>[^\s：:，,。；;｜|（）()]+?)(?P<kind>台词|心声|旁白)[（(](?P<delivery>[^）)]*)[）)]\s*[：:]\s*(?P<text>.+)$')

HEADING = re.compile(r"^【([^】\n]+)】[ \t]*", re.M)
SHOT = re.compile(r"^[ \t]*(?:镜|S)(\d+)[，, \t　]+" + TIME_WINDOW.pattern, re.M | re.I)


def sections_of(text):
    parts = HEADING.split(text)
    return [("参考素材" if title == "当前参考素材" else title, body)
            for title, body in zip(parts[1::2], parts[2::2])]


def shots_of(timeline):
    return [{"id": m[1], "time": [float(m[2]), float(m[3])]} for m in SHOT.finditer(timeline)]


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
            first = {**first, "text": target, "fragments": fragments}
            pos = end
        aligned.append(first)
    return aligned + actual[pos:]


def time_window(value):
    match = TIME_WINDOW.search(value or '')
    return [float(match[1]), float(match[2])] if match else None

def dialogue_records(text):
    records = []
    current_time = None
    voices = {}
    for unit in dict(sections_of(text)).get("声音", text).splitlines():
        voice = re.match(r'^\s*([^\s：:]+?)固定音色[：:]\s*(.+?)\s*$', unit)
        if voice:
            voices.setdefault(voice[1], set()).add(voice[2])
    sections = dict(sections_of(text))
    speech_text = sections.get("动作与对白时间轴", text)
    for unit in speech_text.splitlines():
        # A section boundary ends a preceding timeline window. Never carry a
        # timestamp from the timeline into the separate sound/lock sections.
        if unit.strip().strip('【】[]# ') in HEADINGS:
            current_time = None
        canonical = CANONICAL.match(unit)
        natural = NATURAL.search(unit)
        windows = list(TIME_WINDOW.finditer(unit[:natural.start()] if natural else unit))
        if windows:
            current_time = [float(windows[-1][1]), float(windows[-1][2])]
        matches = list(QUOTE.finditer(unit))
        if natural:
            raw = natural['text'].strip()
            quoted = QUOTE.match(raw)
            raw = (quoted.group(1) if quoted.group(1) is not None else quoted.group(2)) if quoted else raw
            delivery = natural['delivery']
            record = {'text': raw, 'speaker': natural['speaker'], 'delivery': delivery, 'kind': natural['kind'],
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
            record = {'text': raw, 'speaker': None}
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
        match = re.match(r'^\s*([^\s：:]+?)固定音色[：:]\s*(.+?)\s*$', line)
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
