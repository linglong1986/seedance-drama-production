# screenplay-writer · 中文编剧

从一个点子写到分集剧本，或把小说改成可表演的场景。原创和改编共用一个入口。改编时会核对原文、人物知情范围和改动依据。只想润色一场戏，也可以单独提出。

[技能入口](SKILL.md) · [首集选切点](references/first-episode.md) · [爽点与长篇推进](references/serial.md) · [工作表](assets/workbook.md) · [语言精修](references/humanizer-drama.md)

## 安装

在 Codex 中向技能安装器发送下面这句话。

```text
$skill-installer 请从 https://github.com/linglong1986/seedance-drama-production/tree/main/screenplay-writer 安装 screenplay-writer
```

手动安装时，将本目录完整复制到项目的 `.agents/skills/screenplay-writer/`。确认 `SKILL.md` 直接位于这个文件夹内。重新打开项目后，用 `$screenplay-writer` 调用。语言精修流程 `humanizer-drama` 已内置，无需另装。只安装这个文件夹即可独立编剧。

## 试写一场

**原创**

> $screenplay-writer 一位开照相馆的女儿替离异的父亲报了相亲会。母亲抱着外孙女来问，能不能也替她报一个？试两个开头，选一个写成第一集。只交正文。

**小说改编**

> $screenplay-writer 把我附上的这章小说改成两集。保留人物关系和最后一句。先列出原文里不能挪的因果，再给分场正文，把补写内容另列。

**中后段改稿**

> $screenplay-writer 比较这几集里的三次反击，找出拿掉后不影响剧情的一场。换成上次胜利带来的新难题。给两种集尾，并各写下一集的第一个回应。

**只调台词**

> $screenplay-writer 只改母亲的对白。她想留下女儿吃饭，又不肯承认自己怕冷清。保留原有动作、女儿的答话和最后一句。

## 按写作问题查示例

| 要解决的问题 | 方法与示范 |
|---|---|
| 第一集从哪里开始 | [九部首集拆解](references/first-cases.md) · [两种写法对照](references/first-practice.md) |
| 剧情重复、角色被动、误会拖戏 | [问题索引](references/cases.md) · [70 个场面](references/scenes.md) |
| 爽点怎样逐次升级 | [九组跨集对照](references/serial-cases.md) · [两种断集与解锁后的接戏](references/serial-practice.md) |
| 看同一组人物如何写到中段 | 《往左一点》[第一集](assets/first-original.txt) · [第18–19集试写](assets/serial-original.txt) |
| 改编中调序、删合、换说话人 | [拆书与决策](references/source-map.md) · [七组细读](references/close-reading.md) |
| 审稿和交付 | [逐集检查](references/episode.md) · [改稿范围](references/revision-check.md) · [正文和投稿](references/delivery.md) |

按完整项目推进时，依次做定位、方案、结构、人物、前三集小样、分批续写、精修和交付。指定一场或一个问题时，直接处理该部分。要进入后续制作，可将确认过的剧本作为锁稿交给仓库里的 Seedance 制作技能。

## 可选的本地检查

在本目录使用 Python 3.9 或以上版本，无需额外安装依赖。

```sh
python3 scripts/find_cases.py 爽点设计 --limit 1
python3 scripts/find_cases.py 付费卡点
python3 scripts/check_script.py assets/first-original.txt --expected-episodes 1
python3 scripts/check_script.py assets/serial-original.txt --start 18 --expected-episodes 2
python3 scripts/check_revision.py --help
```

格式检查只检查正文形式。案例基于已有事件记录、文字资料和部分视听抽查。付费切点是写作试案，未验证转化效果。内容审核资料供自查，实际投稿前请核对平台现行要求。

本目录提供编剧方法、笔记、模板、示例和脚本，不附研究用原始视频、小说或项目运行记录。请将自己的底稿和项目资料留在私有工作区。Humanizer-zh 的[上游 MIT 许可](references/Humanizer-zh-LICENSE.txt)随附，适用范围见该文件。
