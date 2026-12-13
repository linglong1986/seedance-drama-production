"""Search the bundled Chinese screenplay notes locally, no dependencies."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1] / 'references'
BOOKS = dict(S='scenes', M='mechanisms', R='risks', F='first-cases', B='serial-cases')


def sections(book):
    content = (ROOT / (book + '.md')).read_text(encoding='utf-8')
    return {s.split('　', 1)[0]: s.strip() for s in re.split('(?m)^## ', content)[1:]}


def openings(term, limit, explicit=False):
    """Find first episodes by problem, title, or a literal scene detail."""
    table = (ROOT / 'first-episode.md').read_text(encoding='utf-8')
    rows = [[v.strip() for v in line.strip('|').split('|')]
            for line in table.splitlines() if re.search(r'\| F\d{2} \|', line)]
    if term in ('剧情推动', '剧情推进', '剧情推动方法', '推进剧情'):
        chapter = table.split('## 三、')[1].split('## 四、')[0].strip()
        return chapter
    if not term or term in ('开篇', '开场', '切入点', '开篇切入点', '开场切入点', '开篇切入点和剧情推动方法'):
        return '首集开篇与剧情推进 · 按问题查 F 编号\n' + '\n'.join(
            f'{k}　{label}　{action}' for label, k, action, warning in rows)
    cards = sections('first-cases')
    matches = [k for k, entry in cards.items()
               if term in entry.splitlines()[0].split('｜')[0]]
    if not matches:
        matches = [k for label, k, action, warning in rows if term in label.split('、')]
    if explicit and not matches:
        matches = [k for k, entry in cards.items() if term in entry]
    return '\n\n'.join(cards[k] for k in matches[:limit])


def serial(term, routes, limit):
    """Use exact problem names, or an explicit 长篇 / 跨集 prefix."""
    prefix = re.match(r'^(?:跨集|长篇|连载)(?:[\s：:]+|$)', term)
    if prefix:
        term = term[prefix.end():].strip()
    rows = [[v.strip() for v in row.strip('|').split('|')]
            for row in routes.splitlines() if re.search(r'\| B\d{2} ', row)]
    cards = sections('serial-cases')
    if prefix and not term:
        return '\n'.join(v.splitlines()[0] for v in cards.values())
    for labels, ids, action in rows:
        if term in labels.split('、'):
            out = [term + '　' + action]
            if '付费卡点' in labels:
                out.append((ROOT / 'serial.md').read_text(encoding='utf-8').split(
                    '## 付费卡点和免费追看', 1)[1].strip())
            out.extend(cards[k] for k in ids.split()[:limit])
            return '\n\n'.join(out)
    if prefix:
        matches = [v for v in cards.values() if term in v]
        matches.sort(key=lambda v: term not in v.splitlines()[0])
        return '\n\n'.join(matches[:limit])
    return None


def search(term, limit=2):
    term = term.strip()
    if not term:
        return ''
    key = term.upper()
    # Only read selected sections into the response, preserve editor's ordering.
    if re.fullmatch(r'[BFSMR]\d{1,3}', key):
        key = key[0] + key[1:].zfill(3 if key[0] == 'S' else 2)
        item = sections(BOOKS[key[0]]).get(key)
        if not item:
            return ''
        if key[0] in 'BFS':
            return item
        scenes = sections('scenes')
        ids = re.findall(r'S\d{3}', item)
        if not ids:
            ids = [k for k, v in scenes.items() if key in v.splitlines()[2]]
        return '\n\n'.join([item] + [scenes[k] for k in ids[:limit]])
    first = re.match(r'^(首集|第一集|第1集|开篇|开场)[\s：:]*', term)
    if first:
        found = openings(term[first.end():].strip(), limit, True)
        if found or first[1] in ('首集', '第一集', '第1集'):
            return found
    if term in ('切入点', '剧情推动', '剧情推进', '剧情推动方法', '推进剧情'):
        return openings(term, limit)
    routes = (ROOT / 'cases.md').read_text(encoding='utf-8')
    matched = serial(term, routes, limit)
    if matched is not None:
        return matched
    scenes = sections('scenes')
    rows = [[s.strip() for s in l.strip('|').split('|')]
            for l in routes.splitlines() if l.startswith('| ') and re.search(r'S\d{3}', l)]
    choices = [row for row in rows if term in row[0]]
    if choices:
        label, ids, use, test, warnings = choices[0]
        intro = f'{label}\n{use}\n复验　{test}\n风险　{warnings}'
        matches = re.findall(r'S\d{3}', ids)
        return '\n\n'.join([intro] + [scenes[k] for k in matches[:limit]])
    # Include close readings when the user searches for a title or unique incident.
    deep = (ROOT / 'close-reading.md').read_text(encoding='utf-8')
    entries = re.split('(?m)^## ', deep)[1:]
    if any(term in e.splitlines()[0] for e in entries):
        return '\n\n'.join(e.strip() for e in entries if term in e.splitlines()[0])
    found = openings(term, limit)
    if found:
        return found
    matches = sorted((v for v in scenes.values() if key in v.upper()),
                     key=lambda v: key not in v.splitlines()[0].upper())
    return ('\n\n'.join(matches[:limit]) or openings(term, limit, True)
            or serial('跨集 ' + term, routes, limit))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='按稿件问题、作品简称或 B/F/S/M/R 编号找写法。')
    ap.add_argument('query', help='例如 爽点设计、中后段、付费卡点、B03、首集、F09、S004 或 M27')
    ap.add_argument('--limit', type=int, default=2, help='最多返回的场面数，默认 2')
    args = ap.parse_args()
    if args.limit < 1:
        ap.error('请给出大于零的场面数。')
    result = search(args.query, args.limit)
    if not result:
        ap.exit(1, '没有匹配。请缩短关键词，或查 references/cases.md、first-episode.md 或 close-reading.md。\n')
    print(result)
