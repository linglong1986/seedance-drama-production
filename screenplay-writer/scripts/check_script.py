#!/usr/bin/env python3
"""检查上传 SOP 的 O2 纯正文格式，可校验独立批次。只读 UTF-8 文本。"""
import argparse
import collections
import json
from pathlib import Path
import re
import sys

def positive(s):
    n=int(s)
    if n<1 or n>9999:
        raise argparse.ArgumentTypeError("请输入 1 至 9999 之间的整数")
    return n

def chinese(n):
    if not (1<=n<=9999):
        return str(n)
    s=""
    for pos in range(len(str(n))-1,-1,-1):
        d=n//10**pos%10
        if d:
            if not (pos==1 and d==1 and not s):
                s+="零一二三四五六七八九"[d]
            s+=" 十百千"[pos].strip()
        elif n%10**pos and not s.endswith("零"):
            s+="零"
    return s

def check(text,start=1,expected=None,longform=False):
    issues=[]
    def issue(i,rule,detail,level="ERROR"):
        issues.append(dict(line=i,rule=rule,level=level,message=detail))
    rows=[r.strip() for r in text.splitlines()]
    ep=0
    total=0
    seen={}
    dialogues=collections.defaultdict(list)
    for i,s in enumerate(rows,1):
        if not s:
            continue
        if re.fullmatch(r"第[一二三四五六七八九十零百千〇两]+集",s):
            if ep and not ended:issue(i,"ENDING","上一集缺少（本集完）")
            ep+=1
            current=start+ep-1
            wanted="第"+chinese(current)+"集"
            if wanted!=s:issue(i,"EPISODE_ORDER","此处应为"+wanted)
            scene,ended,cast,body,count,cast_at=0,False,set(),[],0,0
            continue
        if re.match(r"^(?:第.{1,14}集|EP[0-9]+)",s):
            issue(i,"TITLE","集标题单独成行，使用中文数字")
            continue
        if not ep or ended:
            issue(i,"BODY_ONLY","集外内容或重复结束标记，请只输入纯正文")
            continue
        if re.search(r"待填|待补|TODO|TBD|占位符|xxxx|〈填写",s,re.I):
            issue(i,"PLACEHOLDER","发现未清理占位符")
        if s=="（本集完）":
            if not scene:issue(i,"NO_SCENE","没有合法场头")
            if not count:issue(i,"EMPTY","场次缺少动作或对白")
            ended=True
            key=tuple(body)
            if key and key in seen:issue(i,"DUPLICATE","与第%d集内容相同，核实是否错贴"%seen[key])
            seen[key]=current
            continue
        m=re.fullmatch(r"(\d+)-(\d+)\s+(.+?)\s+(\S+)\s+(内|外)",s)
        if m:
            if scene and not count:issue(i,"EMPTY","上一场缺少动作或对白")
            scene+=1
            total+=1
            count=0
            cast=set()
            cast_at=i+1
            if m[1]!=str(current) or m[2]!=str(scene):
                issue(i,"SCENE_ORDER",f"此处应为 {current}-{scene}")
            if i>=len(rows) or not rows[i].startswith("出场人物："):
                issue(i,"CAST_POSITION","场头下一行应为出场人物")
            continue
        if not scene or re.match(r"^\d+-\d+",s):
            issue(i,"SCENE_FORMAT","应先写 集号-场号 地点 时间 内或外")
            continue
        if s.startswith("出场人物："):
            if i!=cast_at:issue(i,"CAST_POSITION","名单应紧接场头且只出现一次")
            parts=[p.strip() for p in s[5:].split("，")]
            if any(not p or re.search(r"[,。;；、]",p) for p in parts) or len(set(parts))!=len(parts):
                issue(i,"CAST_SEPARATOR","人物用中文逗号分隔，不留空项、重复或句号")
            cast=set(parts)
            continue
        body.append(s)
        if re.search(r"V\.O\.|O\.S\.|【第.+集完】|未完待续|本集结束",s,re.I):
            issue(i,"LEGACY","核查旧声音标记或结尾格式")
        if s.startswith("△"):
            if not s[1:].strip():issue(i,"ACTION","动作行不能为空")
            else:count+=1
            continue
        d=re.fullmatch(r"(【VO】)?([^（）：\s【】]+)（([^（）]+)）：(.+)",s)
        if d:
            vo,speaker,hint,line=d.groups()
            if speaker not in cast:issue(i,"SPEAKER","发声人物未列入名单 "+speaker)
            if "VO" in hint or (vo and "OS" in hint) or ("OS" in hint and hint!="OS"):
                issue(i,"VOICE","区分人物（OS）与【VO】人物（提示）")
            dialogues[line].append(i)
            count+=1
        elif s.startswith("【VO】") and "：" not in s and "（" not in s and len(s)>4:
            count+=1
        elif s.startswith(("【VO】","【OS】")) or "：" in s and not s.startswith("【"):
            issue(i,"DIALOGUE","检查人物（提示）：台词或画外声格式")
        elif not re.match(r"【[^】]+】",s):
            issue(i,"UNKNOWN","未识别行，请检查动作符号和对白格式","WARN")
    if not ep:issue(1,"NO_EPISODE","未发现合法中文集标题")
    elif not ended:issue(len(rows),"ENDING","末集缺少（本集完）")
    if expected is not None and expected!=ep:issue(1,"COUNT",f"预期 {expected} 集，实际 {ep} 集")
    for line,locs in dialogues.items():
        if len(line)>=16 and len(locs)>1:
            issue(locs[0],"REPEAT","相同长对白出现于行 "+str(locs),"WARN")
    han=len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002FA1F]",text))
    chars=len(re.sub(r"\s","",text))
    if longform:
        if start!=1 or ep<=70:issue(1,"LONGFORM_EPISODES","完整长篇应从第1集开始，超过70集")
        if chars<70000:issue(1,"LONGFORM_LENGTH","非空白字符不足7万")
        elif han<70000:issue(1,"COUNT_BASIS","汉字不足7万，需确认平台计数口径","WARN")
    errors=sum(x["level"]=="ERROR" for x in issues)
    return dict(scope="仅检查正文形式和计数，未核内容、时长、人工签审和平台结果",episode_count=ep,
                scene_count=total,han_count=han,non_whitespace_characters=chars,errors=errors,
                warnings=len(issues)-errors,issues=issues)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path)
    p.add_argument('--start',type=positive,default=1,help='首集编号，默认1')
    p.add_argument('--expected-episodes',type=positive,help='应有集数，批次按本批数量填写')
    p.add_argument('--longform',action='store_true',help='检查整部长篇体量')
    a=p.parse_args()
    try:
        report=check(a.file.read_text(encoding="utf-8-sig"),a.start,a.expected_episodes,a.longform)
    except (OSError,UnicodeError) as e:
        p.error(str(e))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 1 if report["errors"] else 0

if __name__=="__main__":
    sys.exit(main())
