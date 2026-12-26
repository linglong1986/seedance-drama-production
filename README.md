# KSR Style DNA · 短剧导演调度（Gemini 网页版）

把已有剧本或动作写成逐镜调度，按需出导演分镜表，也可单独查接戏、局改或做跑片纠偏。保留原话、镜号、时码和已定动作。沿用旧版名称 `storyboard-seedance-lite`，方便直接替换。

**默认采用红果商业短剧模式，成片为 9:16 竖屏，视觉风格为「都市高颜值精品短剧，偶像剧质感」。** 三项可分别指定。例如只说「本场改用 16:9 横屏」，模式和视觉风格继续沿用。也可切换到 DNA 原生模式或项目自定义模式。

## 导入或替换

1. [下载 gemini-lite 分支](https://github.com/linglong1986/seedance-drama-production/archive/refs/heads/gemini-lite.zip)并解压。选择打开后直接能看到 [SKILL.md](SKILL.md) 的那层文件夹，保留 `references/` 和 `scripts/` 两个子目录。
2. 打开 [Gemini 网页版](https://gemini.google.com/)，进入「自定义 → Skill」。首次使用选「创建 → 上传」。更新旧版时打开 `storyboard-seedance-lite`，选「更多 → 替换 skill」。
3. 上传整个文件夹，核对名称和附件后创建或保存。只粘贴入口正文会遗漏参考资料。剧本、定妆图、场景图和上段末态随具体任务在对话里提供。

参见 Google 的[第三方技能迁移说明](https://support.google.com/gemini/answer/18977944?hl=zh-Hans)和[网页版创建与管理说明](https://support.google.com/gemini/answer/17094296?co=GENIE.Platform%3DDesktop&hl=zh-Hans)。

## 可直接试用

| 在对话里发送 | 应得到的结果 |
| --- | --- |
| 写调度。一次性场景，人物免图。女儿已经攥住伞柄，父亲松开右手，女儿把伞往他那边偏了偏。固定单镜，无对白。 | 一段调度，交接不重演，不加对白。 |
| 把上面的动作拆成导演分镜表，保留固定单镜，按 5 秒排。 | 一张五列分镜表，只有一行镜头，总长 5 秒。 |
| 只查接戏。07 末右手持唯一一部手机，08 接同一瞬间，没换手却变成左手持机。 | 按镜号指出换手矛盾并给最小建议，保留原稿。 |
| 只改 08 的持机手，其他内容和时码照旧。 | 只给指定字段的替换内容。 |

一次性场景免场景图和位置图。反复出现的场景缺少必需图时，只暂停依赖它的部分。需要跨段锁定站位时，每段至多用一张 16:9 横版单幅全景。位置图的横幅不改变成片画幅。

[离线遮脸脚本](scripts/mask_position_faces.py)只用于人物位置图，需 Python、Pillow 和逐脸坐标。网页端无法运行时，按[遮脸流程](references/storyboard.md#人物位置图的遮脸处理)在原图副本上处理并回传核对。日常写调度、出表和查稿无需运行脚本。

## 核对随附资料

更新后可在新对话里选中该技能，发送下面这段话。

> 只核对技能附件。请逐份打开 references 内的 Markdown 文件，按文件名列出各自的一级标题。再按原顺序列出 short_drama.md 的全部二级标题，抄出 continuity.md「手机与屏幕」的第 2 条。单列无法读取的文件，另报遮脸脚本是否可见，不运行脚本。

完整分支共 16 个文件，含入口、此说明、13 份参考资料及 1 个脚本。若只读到旧版 5 份资料，检查上传的分支与文件夹层级，再替换整项技能。

| 用途 | 参考资料 |
| --- | --- |
| 调度与写法 | [风格 DNA](references/style_dna.md) · [笔法模板](references/penfa_template.md) · [调度语法](references/staging_grammar.md) |
| 拍法与节奏 | [准备与终审](references/director_preflight.md) · [分镜方法](references/storyboard.md) · [短剧节拍](references/short_drama.md) · [35 条镜头语言原则](references/ksr_principles.md) |
| 表演 | [角色主档](references/acting_craft.md) · [24 组情绪映射](references/emotion_performance_map.md) · [演出执行](references/performance_execution.md) |
| 接戏与返修 | [空间演算与接戏](references/continuity.md) · [取景与可拍性](references/framing.md) · [23 类修正案例](references/fix_cases.md) |

本版依据 [主分支 cb879af](https://github.com/linglong1986/seedance-drama-production/tree/cb879aff4e437afe08fc779f88aeb6fc015b3150) 整理。技能运行时使用随附资料，无需从 GitHub 获取文件。
