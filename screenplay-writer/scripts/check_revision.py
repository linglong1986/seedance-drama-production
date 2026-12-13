#!/usr/bin/env python3
"""Compare two UTF-8 screenplay drafts. Reports structural changes, never edits files."""
from pathlib import Path
import argparse
import json
import re
import sys

DIALOGUE = re.compile(r'^(?P<vo>【VO】)?(?P<name>[^：:（(\s【】△]{1,32})(?P<hint>（[^）]*）|\([^)]*\))?\s*[：:](?P<line>.*)$')
NUMBER = re.compile(r'[0-9０-９]+(?:[.,，．][0-9０-９]+)*|[零〇一二三四五六七八九十百千万亿两半]+(?=元|万|亿|天|年|次|遍|号|个|点|时|秒|分|周|块|岁|月|成|折)')
TERMS = re.compile(r'可能|也许|大概|或许|听说|据说|据称|肯定|一定|已经|还没|没|不|从未|未必|不能|别|只有|如果|最多|至少|以上|以下|超过|计划|打算|明早|昨天|明天|今天|周[一二三四五六日天]|现在|到账|借给|欠|承诺')

def parse(line):
    t=line.strip()
    if t.startswith(('出场人物：','出场人物:','人物：','场次：','时间：','地点：')):
        return ('fixed',line,'',line)
    if t.startswith('△'):
        return ('action','△','',t[1:])
    m=DIALOGUE.fullmatch(t)
    if m:
        hint=m['hint'] or ''
        medium='VO' if m['vo'] else ('OS' if 'OS' in hint.upper() else '现场')
        return ('dialogue',line[:line.rfind(t)+m.start('line')],(m['name'],medium),m['line'])
    if t.startswith('【VO】'):
        return ('audio','【VO】','',t[4:])
    return ('fixed',line,'',line)

def compare(before,after,scope='language',speaker=None,locks=()):
    a,b=before.splitlines(),after.splitlines()
    errors=[]; review=[]
    def add(dest,rule,i,detail):
        dest.append(dict(rule=rule,line=i,detail=detail))
    if not before.strip() or not after.strip():
        add(errors,'EMPTY',None,'缺少非空原稿或修订稿')
    if len(a)!=len(b):
        add(errors,'LINE_COUNT',None,'出现增删行，需按原稿逐行复核。原稿 %d 行，修订稿 %d 行'%(len(a),len(b)))
    if speaker and not any(parse(x)[0]=='dialogue' and parse(x)[2][0]==speaker for x in a):
        add(errors,'NO_SPEAKER',None,'原稿未找到指定发声人')
    for term in locks:
        if not term or term not in before:
            add(errors,'LOCK_ABSENT',None,'原稿中找不到待锁定文字 '+repr(term))
        elif [(i,x.count(term)) for i,x in enumerate(a,1) if term in x]!=[(i,x.count(term)) for i,x in enumerate(b,1) if term in x]:
            add(errors,'LOCK_CHANGED',None,'锁定文字发生变化或被移动 '+repr(term))
    changes=0
    for i,(x,y) in enumerate(zip(a,b),1):
        if x==y:continue
        changes+=1
        k,head,identity,body=parse(x)
        k2,head2,identity2,body2=parse(y)
        if k!=k2:
            add(errors,'LINE_TYPE',i,'行类型改变，核对标记及是否发生错位')
            continue
        if k=='fixed' or (scope=='action' and k!='action') or (scope=='dialogue' and k!='dialogue'):
            add(errors,'SCOPE',i,'改动了范围外或无法识别的行')
            continue
        if k=='dialogue':
            if identity!=identity2:
                add(errors,'SPEAKER_OR_VOICE',i,'发声人或 OS、VO 声源改变')
            elif head!=head2:
                add(errors,'CUE',i,'人物提示或对白前缀改变')
            if speaker and identity[0]!=speaker:
                add(errors,'OTHER_SPEAKER',i,'指定角色以外的台词发生变化')
        if body.strip() and not body2.strip():
            add(errors,'MISSING_TEXT',i,'动作或台词被清空')
        if re.findall(r'【[^】]*】',body)!=re.findall(r'【[^】]*】',body2):
            add(errors,'TECH',i,'行内技术标记或字幕发生变化')
        for rule,pattern in [('NUMBER',NUMBER),('MEANING',TERMS)]:
            u,v=pattern.findall(body),pattern.findall(body2)
            if u!=v:add(review,rule,i,{'原稿':u,'修订':v})
    return dict(scope=scope,speaker=speaker,compared_rows=min(len(a),len(b)),different_rows=changes,
                errors=errors,review=review,notice='逐行比对仅供定位。另核单位、否定、归因、潜台词、知情和下一句。')
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    p.add_argument('--scope',choices=['language','dialogue','action'],default='language')
    p.add_argument('--speaker',help='只允许指定角色的对白变化，自动限定为 dialogue')
    p.add_argument('--lock',action='append',default=[],help='锁定在原行出现的连续文字，可重复指定')
    a=p.parse_args()
    if a.speaker and a.scope=='action':p.error('--speaker 不能和 --scope action 同用')
    try:
        result=compare(a.before.read_text(encoding='utf-8-sig'),a.after.read_text(encoding='utf-8-sig'),
            'dialogue' if a.speaker else a.scope,a.speaker,a.lock)
    except (OSError,UnicodeError) as e:p.error(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if result['errors'] else 0
if __name__=='__main__':
    sys.exit(main())
