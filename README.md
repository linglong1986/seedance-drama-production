# Seedance 短剧制作 · 编剧、导演与提示词

从 [SKILL.md](SKILL.md) 进入。用短剧叙事决定观众何时看懂，用 KSR 设计怎么拍，再把选定的镜头写成 Seedance 可执行的画面。分镜、表演和原话合写一次。只交分镜时到此结束。

> 使用 $seedance-drama-production。按这场锁稿只交导演分镜。保留原台词和镜数，让我看清谁先听懂、谁还在误会，标出下一段要接的动作。

> 使用 $seedance-drama-production。沿用已批分镜和音色，只交本段 Seedance 送模稿。缺素材时列出对应镜号和用途。

## 六文件轻量版

| 模块 | 什么时候读 |
| --- | --- |
| [入口](SKILL.md) | 先核范围、版本与交付终点 |
| [短剧叙事](references/short_drama.md) | 选题、开场、情绪起伏、揭示时机、镜长与集尾兑现 |
| [KSR 镜头语言](references/ksr_principles.md) | 用原编号 K01–K35 选视点、机位、调度、声音与切点 |
| [表演工艺](references/acting_craft.md) | 用共同事件、人物目标、身体和微表情写出反应差异 |
| [空间与连续性](references/continuity.md) | 设计机位前定布局，接戏时查首末态、知情、光向与素材职责 |
| [Seedance 转写](references/prompt_writer.md) | 从已定分镜写每段独立正文，或按需交十五栏 |

在仓库根目录运行下列命令可分别导出轻量版与独立选题库。只需 Python 标准库。输出用新文件名。只做分镜或提示词时只需第一条。

```sh
python tools/package_skill.py seedance-drama-production-lite.zip
python tools/package_skill.py --ideas idea-bank.md
```

将 ZIP 内的 `seedance-drama-production/` 解压到 `.agents/skills/`，保留 `references/` 层级。轻量版与完整版共用技能名，同一目录选装一个，升级时保留旧项目和对应安装。需要选题时单独提供 `idea-bank.md`。库中 100 条创意取自[原文](references/编剧+分镜-%20Short%20Drama%20Screenwriter.md)末节，分镜和转写不加载。

**来源与取舍**　按 [Short Drama Screenwriter](references/DIRECTION_AUDIT.md)、[KSR Director Plus v5](references/KSR_DIRECTOR_PLUS_V5_MIGRATION_AUDIT.md)、[Writer 原稿](seedance-prompt-compiler/references/seedance-prompt-writer.source.md)和[扩展稿](references/提示词编译%20-%20Seedance%202.5%20Prompt%20Writer.md)重组。参考[微表情库](references/真人短剧通用微表情库.md)与[空间合同](seedance-location-designer/references/stage-contract.md)。保留原理和适用条件，原版镜长、群演数、运镜偏好和资产预设不覆盖锁稿。

**按需进入制作**　仅完整仓库提供[资产制作](seedance-asset-designer/STAGE.md)、[正式编译](seedance-prompt-compiler/STAGE.md)和[独立 G7](seedance-g7-reviewer/STAGE.md)。获批节拍、空间图和合写分镜按 [E03 示例](examples/E03/E03-01.json)作为项目依据进入 `source_files`。六份创作文件不替换 DIRECT 和 G7 已绑定的六项规则，也不会被整包塞进每段请求。

## 完整版 · DIRECT 连载制作

[安装和使用](references/asset-guide.md) · [人物四宫格](seedance-asset-designer/references/character-four-grid.md) · [两段完整示例](examples/asset-flow/README.md) · [附件取舍](references/asset-migration.md) · [测试与开销](references/asset-report.md)

全剧锁稿 → 人物、音色与视觉规划 → 全剧资产库 → 每集节拍、场景调用、分镜、表演、关键帧和连续性 → 逐段编译 → 每集一份 G7 外审包。使用一个 Skill 和既有 v9.9-DIRECT 清单格式。项目和每集均可只做文字设计。

**每次人物四宫格只接收同角色同年龄版的一张获批大头照母图。** 换装、转绘、局改和失败重试也适用。母图不占正片槽位。入口不支持宫格时使用已单独验收的面板。

新制美术图直接用 GPT 生成，实片接镜帧用本地 Python 处理。见[串行接戏与字幕交付](references/serial-delivery.md)。按委托区分写提示词和实际出图。默认四宫格上排为正脸、约 25° 侧脸，左下为完整背身，**右下正身整体等比放大，从锁骨下方取景到完整鞋底，头、脸、颈部均在画外**。沿用已批 A 版的旧项目保持原版式。场景采用 Locations 的文字空间设计，制图时使用一条七段提示词独立出两张单幅空景，人工选片。

如从 1.0 升级，保留原冻结任务及对应安装，参考[迁移和绑定](references/asset-guide.md)为新任务复核模板版本、当前母图和上传职责。回片验收和完整测试需执行 `python -m pip install -r requirements-media.txt`，并确保 PATH 中有 FFmpeg 和 ffprobe。仅使用基础工具可安装 `requirements.txt`。

## 项目默认省 Token

直接交代集数和交付范围即可。例如「继续第 8 到 12 集，沿用已批资产和音色，只交送模稿、异常和各集外审包」。只要分镜时一次写完镜头、表演及逐句原话，不启动正式编译。续集只读上集末态、本集材料与变动项。不重复写导演说明、微表情表、九问或逐段自审报告。

新项目默认 `series`，批量默认 `--scene-size 2`。正常使用不需要手动切换。对已有完整方案的普通戏，模型只写一份十五栏和必要备注，程序生成送模稿并逐段校验。G7 仍由独立上下文每集审一次。复跑同版冻结任务不重新写稿。视频仍按实片依赖依次生成。

已准备好正式清单和 Codex CLI 时，在项目副本内运行。以下以仓库提供的 [E06 预排](examples/serial-flow/README.md)为例，第二条命令会调用写稿模型。

```sh
python tools/scene_plan.py work/E06/scene.json work/E06/E06-01.json work/E06/E06-02.json --write
python tools/direct_batch.py work/project.sqlite work/E06/E06-01.planned.json work/E06/E06-02.planned.json --report work/E06-run1.json
```

- `--report` 指向新文件，完整结果留存本地，只在终端输出用量、进度、待补和异常。重跑用同一登记库和新的报告名。待验草稿会产生非零退出码，查 `canvas_pending` 和 `canvas_gate`，不要据此重写整集。
- 新的 `v9.9-DIRECT` 清单缺省使用 `series`。在登记前明确写入 `creation_rule_mode` 可覆盖默认值。已有显式选择和已冻结版本保留。复杂调度、关键情绪、武打等由 Skill 判断并选 `auto`。程序依据资料结构回退，不负责鉴定剧情复杂度或批准状态。
- 批量只合并同一场内连续待写、来源和上传映射一致、规则相同且各自预检通过的 `series` 段。每次最多 2 段，可用 `--scene-size 1` 恢复逐段隔离，或显式选 3、4。独立场次、跨集、旧冻结稿和未就绪段不混写。合写共用真实会话，不能声称逐段独立上下文。上一段校验失败时不交付依赖段。
- 仅用网页版且无法启动 Codex CLI 时，按相同原则在当前会话一次完成同场文字草稿，勿模拟回执或声称已正式冻结。能运行本地工具时复用同版检查和已有稿件，无须把日志全文贴进会话。

## 编译前先核全局，缺图返回设计与生成

即使只委托一段，也先复用或补做[第一阶段全局规划](references/series-planning.md)。Skill 把本段适用的结论和应备图片写入 `series_plan`。只有明确无需参考图时才走纯文字。缺图先查库，必要时回到[参考图设计与生成](seedance-asset-designer/STAGE.md)，按授权制图。核图、批准和绑定后恢复原段。实片接镜帧仍由上段验收原片提取。

运行 `python tools/direct_pipeline.py preflight examples/E03/E03-01.json` 可以在写稿前检查。新编译任务和旧清单迁移见[字段、缺图任务及恢复示例](references/compile-preflight.md)。

## 逐集写提示词，视频多组并行、组内串行

**提示词**按指定集序逐集推进，集内按已核实的播序推进，常规戏同场合写。如果第 3 集开场 A1 需要第 2 集末段，A2 又承接 A1，交接未完成时就把 A1、A2 记入 `deferred`，先写独立的 B1、B2，再继续后续集。同批上游完成后回头补写。若上游尚未就绪，保留排队记录，下次运行复用已经冻结的稿件。

**视频**按接戏依赖分组，独立组有空位就能开工。若 A1 还在等回片，B1 已验收并完成接镜绑定，B 组可以直接推进 B2。某一组出现字幕、错版或接戏问题，只暂停受影响的任务。交付、剪辑和字幕始终按原播序排列。**生成的视频保留原文件，逐段提供原片链接，分段和整章 SRT 单独交付。** G7 文字外审仍按集导出 ZIP。

集内按场景表分组，跨集未断戏时继续等待上集末段的实片和接镜帧。视频候选不设固定集数上限。每组的后续段可先预排文字。查看 `scene_groups` 了解等待原因，`canvas_ready` 每组最多列出一个待核的送模候选。实际视频依赖上段实片验收和接镜绑定，需另有生成授权。详见[分组和执行](references/scene-continuity.md)。

## DIRECT 工作流

从锁稿和参考素材出发，依次完成整集节拍、场景图设计、导演分镜、表演任务和逐 Clip 提示词。场景图默认采用文字布局，同场复用，生成图片单独按需进行。需要独立审查时，工具将同一集的冻结候选和依据汇总成一份 G7 外审包。

[技能入口](SKILL.md) · [专业能力继承审计](references/DIRECTION_AUDIT.md) · [导演选案](seedance-director/references/scene-direction.md) · [历史修订](RULE_AUDIT.md) · [门口戏示例](seedance-prompt-compiler/references/template-v9.7.txt) · [官方指南核读](seedance-prompt-compiler/references/official-guide-audit.md) · [整集导出](seedance-g7-reviewer/references/review-pack-export.md) · [外审后修订](references/external-g7-revision.md)

**从点子或小说开始**　可单独安装 [中文编剧技能 screenplay-writer](https://github.com/linglong1986/screenplay-write)，完成原创、改编、分集、台词精修与审稿。确认锁稿后再进入制作流程。

## 更新已有项目

本次[规则绑定](references/G7_RULE_BINDINGS.json)为 1.24。旧冻结包和对应安装应成对保留。新建 DIRECT 清单明确写 `"subtitle_policy": "NONE"`，另交外挂 SRT。每次登记为同一段选定一个版本，旧冻结记录继续保留。新版本使用独立清单和输出路径，避免重跑过时的整批清单切回旧版。

DIRECT 段号统一采用 `E数字-数字`，如 `E06-01`。单段和批量均需场景计划。独立段也用一段式场景表核实起点。未核实的稿件仅供预排。见[从首段回片到第二段绑定的完整示例](examples/serial-flow/README.md)。

正式提交时保存候选返回的 `binding`。回片任务带上项目登记库 `registry` 和这份记录，按[串行接戏与字幕交付](references/serial-delivery.md)复核。旧扫描缺少画面起止时间 `video_span_ms` 时需重扫，历史待审项保持隔离。外审包中 `预排/` 下的稿件禁止送模。

## 规则从哪里读

日常使用从 [SKILL.md](SKILL.md) 进入。编译和 G7 共用[同一份清单](references/G7_RULE_BINDINGS.json)，五份核心规范在 `direct-core/`，第六份是[场景设计合同](seedance-location-designer/references/stage-contract.md)。查旧配置见[历史入口](direct-core-contract.md)。[来源复核](references/DIRECTION_AUDIT.md)说明如何按需导出完整迁移表。

如果用 ZIP 手动更新，请解压到新目录，保留原安装和项目文件。直接覆盖旧目录会留下新版已移除的文件。

## 同一场戏换角度，如何直接拼接

> 使用 $seedance-drama-production，同场尽量一次生成，保持布景、人物位置和道具状态。同场必须拆段时按上一段实片串行接戏。分镜建字幕表，回片验解码、抽查画内字幕，交原片和整章外挂字幕。

**Seedance 2.5 送模默认每段 4–30 秒，一段可以有多个镜头。** 双人中景、交接物件的手部特写、接收者的反应都可以排在同一段。需要分段时，Skill 先找动作落稳的时刻，再选择满足时长限制的最少段数。已锁定段超出入口范围时报告冲突，保留原切点和台词。通用文字规划及其他入口的时长选项见[切点规则](references/scene-continuity.md)。

见[同场接戏](references/scene-continuity.md)。原版 Locations 定空景与地标，Prompt Writer 把人物和道具落实到每镜。包内含 v1.2 [英文原稿](seedance-prompt-compiler/references/template-v1.2-en.txt)、[中文译稿](seedance-prompt-compiler/references/template-v1.2.txt)和[站位逐项对照](seedance-prompt-compiler/references/template-v1.2-en-notes.md)。对照[第一段中景](examples/E03/E03-01.model.txt)和[第二段近景](examples/E03/E03-02.model.txt)，切点上两人的手仍搭着同一条围裙。下面的命令可离线预览两段分工。

```sh
python tools/scene_plan.py examples/E03/scene.json examples/E03/E03-01.json examples/E03/E03-02.json
```

## 相邻 Clip 怎样接镜

**按实际播序，前段末镜的落幅和后段首镜的起幅必须换景别。** 编译中间一段时，开头对照上一段的结尾，结尾再对照下一段的开头。推拉镜头看切点当时的画面。只改焦距、机位或景别名称，观众看到的人物大小几乎没变，仍要重排。

以[《合影》末镜](examples/E04-01/execution.txt)为例，假设下一段仍拍这对母女，下表的 E04-02 只演示接法。

| 切点 | 编译进各自提示词的画面 |
| --- | --- |
| E04-01 镜03 落幅 | 双人中景，画面下沿到大腿。母亲在左，女儿在右。女儿右手已挽住母亲左臂，左手提包垂在画右外侧。两人一同抬眼看向镜头。 |
| E04-02 镜01 起幅 | 双人近景，头顶留少量空间，下沿到肩。仍从正面拍，母亲在左，女儿在右，肩膀靠在一起，视线已经落在镜头上。挽臂和提包的手保持原位，留在画外。 |

切近让人看清两人的神情。下一段别再演一遍挽臂、抬眼。回片时对照切前最后几帧和切后最初几帧，核对运动方向、动作进度、眼神、表情余韵和声音。换景别能减少同构图硬切的跳感，编码掉帧和帧率问题另查。

[《试工最后一天》节拍表](examples/E03/beats.json)演示可选的 `last_size` 与 `first_size`。新同场批量流程由 Skill 在编译前填齐每个直拼切点的两侧景别。相同或缺失会在创作前报错。执行稿和画布提示词都须保留切点景别，偏离计划或无法定位时不交付该段送模稿。旧清单中两端明写相同景别也会在生成前报错。整集检查另从两份执行稿提取景别作对照。缺播序或有重剪时按实际剪辑表逐对核实。见[检查说明](seedance-g7-reviewer/references/review-pack-export.md)。

## 先看戏剧任务，再定镜长

未锁镜头先按[七类戏剧任务](references/short_drama.md)试排。例如开篇冲击可试 0.8–2 秒，情绪重场可试 4–8 秒。常规戏可按整秒粗估或只写镜头顺序。把动作落点、台词或情绪变化作为切镜信号，给表演留出自然浮动。用「短暂停顿」「尾音跨切」交代先后，避免给眼神、脚步和尾音逐项分配小数秒。已批时窗原样保留。

镜 33 的动作可以这样写。

> 许卫东放下两只编织袋，朝车窗走近两步。等王秀兰说完，他皱眉低声制止。

正式 DIRECT 仍登记获批的镜头和发声时窗。普通动作沿用镜头时段，锁稿原话另行写全。画外同期、跨句动作与登记接戏点只标覆盖它们的必要时段。已批起止、切点和素材源时码含小数也照录，禁止取整。固定音色、DIRECT 和独立 G7 的检查照常执行。书面时窗表达设计意图，精确切帧、声画同步与字幕以实际回片和剪辑为准。

参考[火山引擎教程](https://docs.volcengine.com/docs/ark/seedance-2-5-and-2-6?lang=zh)、[提示词指南](https://console.volcengine.com/ark/region%3Acn-beijing/docs/seedance-2-5-prompt-guide)与[仓库核读记录](seedance-prompt-compiler/references/official-guide-audit.md)。

## 微表情和当句语气怎样写

先找人物正努力维持的样子，再找让它改变的那句话或动作。近景选一个观众看得见的细节，交代从什么时候开始、保持到哪里。听见动静可以立即看过去，听懂暗示后的决定可能迟一拍。脸上还维持着笑，说话已经变短，也可能正好相反。见[九种情境和同一句话的五种试法](seedance-acting/references/reaction-beats.md)。

[门口戏](examples/E02-01/model_prompt.txt)里周远问“你真的要走？”，起声急，看见林夏停步才把尾音放轻。动作单独写，能听到的变化放在原句前。要复核已定的关键读法，可在[清单](examples/E02-01/manifest.json)对应的 `dialogue[]` 事件加 `delivery_cue`。工具只在该句自己的语气括号中找这段原文，重复台词各查各的。同一事件按批准的相同时窗分行时，逐行查找，紧挨短语的常见否定词会提示复核。用目标语言按这个读法实测后，可另填 `read_aloud_s`（秒，含句中停顿）。超出该句时间轴会提醒复核，不自动加速、改词或挪动时窗。

## 同一角色跨段怎样保持音色

[音色锁定与字段表](seedance-acting/references/voice.md) · [可填写模板](seedance-acting/references/voice-profile.template.json) · [JSON Schema](schemas/voice_profiles.schema.json)

先看[许宁留语音的十五栏](examples/E05-01/execution.txt)和[可直接试的送模稿](examples/E05-01/model_prompt.txt)。她怕吵醒隔壁的孩子，床板一响，手机凑近了，声音也轻下来。[对照试声](examples/E05-01/tryout.md)给出一次只改一处的听法。

以 v1.2 英文原稿为参照，中文为同稿译本。16 个描述维度、6 个可选试声项用于建档，6 个锁定字段管理身份、版本、状态、依据与原文。[许宁的档案](examples/E05-01/voices.json)保留了未知项。实际声音栏每个有词者只列一行批准原文，具体语气随台词走。原 15 键档案和已批准的短音色照旧可用。

需要跨段自动对照时，参考[第一段](examples/E03/E03-01.json)和[第二段](examples/E03/E03-02.json)，将同一份[音色档案](examples/E03/voices.json)及其 SHA256 绑定到 `source_files`，类型为 `voice_profiles`。使用 `requirements.txt` 中的依赖校验档案。每个有词角色在声音栏独占一行“姓名固定音色：原文”。工具在创作前核对每句 `voice_ref`，完成后再对照【声音】与送模稿。已有清单可继续使用，未绑定共享档案时需人工对照跨段音色。

[换声与混合音频示例](seedance-acting/references/voice-binding-examples.md)说明如何为已批准的回忆段绑定音色版本，以及用一个上传槽给不同角色划分参考时段。前者使用成片时间，后者使用源音频时间。登记了素材文件 SHA256 的项目须核对清单与素材索引中的值。

## 保留十五栏，另出送模稿

> 用原来的表演 Skill、Prompt Writer 和中英文模板做完这场戏，保留十五栏，再按官网指南给我一份可以直接发给 Seedance 的送模稿。

| 场景 | 原稿 | 送模稿里要看什么 |
| --- | --- | --- |
| 留语音 | [十五栏](examples/E05-01/execution.txt) | [现场声](examples/E05-01/model_prompt.txt)里，许宁听到隔壁动静，后半句放轻了，声音身份照旧。 |
| 门口 | [十五栏](seedance-prompt-compiler/references/template-v9.7.txt) | [一镜到底](examples/E02-01/model_prompt.txt)里，林夏听着还在走，周远见她停步才放轻尾音。 |
| 合影 | [十五栏](examples/E04-01/execution.txt) | [三镜](examples/E04-01/model_prompt.txt)保留两次画外提醒。观众先看见母亲摊手，女儿后看见。 |

按[表演与模板对照](seedance-prompt-compiler/references/template-v1.2-en-notes.md)复核，再做[送模前整理](seedance-prompt-compiler/references/model-prompt.md)。只复制送模正文，画幅、总时长等在生成入口设置。火山方舟[接口说明](https://docs.volcengine.com/docs/zh/ark/create-video-generation-task-api.md)建议中文不超过 500 字、英文不超过 1000 词。超出时提示复查，保留完整原话与必要动作。

同场拆段只可批量预排。原片有画内字幕或内嵌字幕轨即判不合格，转人工审核。疑似或未验也禁止抽接镜帧、沿用旧帧和启动后段。要同时生成送模稿，在登记前给相应 Clip 的 manifest 增加 `"delivery": "model_prompt"`。默认从十五栏在本地整理送模稿。其他模式同次写两份稿，十五栏仍是冻结候选。运行目录保留依据和对照报告。外审 ZIP 仅将场景状态为 `FIRST` 或 `FRAME_BOUND` 且通过对照的稿件放入 `送模/集号-段号/版本/`，场景未核实、实片待验或外部门禁已失败的稿件归入 `预排/`。对照失败时标记 `BLOCKED`，不导出可复制的送模稿。通过后另存 `model_prompt.txt`，仍需人工对照表演、构图、动作和末态。G7 回执继续绑定十五栏。送模稿还核对常见中英文引语、动作时码和字幕冲突。自然语言有歧义，仍应逐句核对画内文字、发声和剪辑时窗。

已有两份文本时，可单独运行以下检查。它核对本项目的标准镜号、发声行、音色和素材映射，粗估汉字与英文单词数量，不改写文件或调用模型。

```sh
python tools/model_prompt.py examples/E04-01/manifest.json examples/E04-01/model_prompt.txt
```

要检查精简时有没有丢掉关键表演，可在 [manifest.json](examples/E04-01/manifest.json) 顶层按 `shots[].id` 填写可选的 `performance_cues`。每镜列出按发生顺序排列的非空短语，采用送模稿的措辞。只检查末镜时可这样写。

```json
{
  "performance_cues": {
    "shot-03": ["女儿右手挽上母亲左臂", "母亲收紧左臂"]
  }
}
```

工具只在指定镜的画面描述里依次找短语，包括镜号同行的动作，跳过发声行、引文和固定音色。移到别镜或同义改写会报 `performance_cue_missing`，顺序颠倒会报 `performance_cue_order`。提醒在 `review` 中列出镜号和短语，批量交付也写入 `model_check.json`，不阻止导出。常见的否定写法会提示 `performance_cue_negation`。工具只看文字线索，否定范围、动作动机和成片节奏仍需人工复核。已有清单可以不填此项。

### 关键反应发生在哪一句之后

《合影》有两句相同的提醒。只有第二句说完才换包，用事件 ID 绑定，不靠台词文字猜。以下为可选的清单字段。

```json
{
  "performance_triggers": [
    {"shot_id": "shot-03", "after_dialogue": "D02", "source_cue": "左手接稳身前的提带", "cue": "左手接稳提带"}
  ]
}
```

`source_cue` 在十五栏时间轴查找，省略时沿用送模稿的 `cue`。两稿均可把动作行放在对应台词之后，用「等对方说完」表明触发。已写动作窗时仍核对起点与书面收声时间。动作提前、提示不清或无法唯一定位时交导演复核。仅给确定要等到一句话结束的动作登记，别把抢话、边听边走或半句中的停顿也套进去。

- 给 `dialogue[]` 登记 `kind`（台词、旁白或心声），与 `screen_position` 分开。旧清单省略时，遇到心声或旁白会提醒。角色能否听到仍须对照锁稿。
- 多镜 DIRECT 送模稿保留“镜号，起止秒，画面”。单镜连续拍摄可省略镜头总时段。用 `text_locks` 保护须逐字保留的约束，例如“无快门声”。
- 同一份素材清单约束两份稿，按已确认的 `upload_slot` 混合排列图像、音频与视频。检查输出里的 `source_review` 保留上游提醒，`review` 列送模稿提醒。两份都不代表回片通过。

## 同一句话拍两次

[成片与构图分析](seedance-director/references/framing.md)把取景、听者与切点放在一起看。[合影](examples/E04-01/plan.md)用两种拍法比较观众何时看见母亲松手。再看[三镜执行稿](examples/E04-01/execution.txt)，两句画外提醒原字相同，女儿第一次只挪脚，第二次才换手挽住母亲。

[《合影》V5、V6 试拍对照](examples/E04-01/review-v5-v6.md)另试让女儿主动靠近。比较同框、拍停住的包和拍换手的过程，看看哪一镜让人看懂她为何要腾出右手。

## 试写一场戏

将仓库检出到项目的 `.agents/skills/seedance-drama-production/`，使 `SKILL.md` 位于这个目录的根部。若下载 GitHub ZIP，请将解压目录的 `-main` 后缀去掉。也可直接在仓库中指定读取根目录的技能入口。

### 竖屏短剧《试工最后一天》

> 使用 $seedance-drama-production，读取 examples/E03/locked.md 和 examples/E03/beats.json，先做文字场景图，不生成图片。再设计两段分镜，保留原话与发声时间，拍出姚宁怎样误解了罗姨。给出揭示答案的切点和两段执行稿。

跟着[集节拍](examples/E03/beats.json)看[文字场景图](examples/E03/location-map.md)，再读[导演选案与对白九问](examples/E03/plan.md)。[前八秒](examples/E03/E03-01.txt)拍清姚宁将围裙推过去，[后八秒](examples/E03/E03-02.txt)让围裙原路回来，才让钥匙入画。中间十秒无对白，有动作、关系变化和声音。两段共用地图，未占用图片槽位。

### 八秒门口戏

> 使用 $seedance-drama-production，读取 examples/E02-01/locked.md 和 examples/E02-01/acting-plan.md。先按站位试排一遍无声的门口戏，再把原话放回动作里。保留固定机位、原文和发声窗。只交十五栏执行稿和块外待验项。

把[表演设计](examples/E02-01/acting-plan.md)与[八秒执行稿](seedance-prompt-compiler/references/template-v9.7.txt)放在一起看。林夏听到问话还在往前走，周远见她停步才把尾音放轻。她侧身要过，周远这才让开。一场戏中的语气、动作和反应互相影响。只用已有的门口、箱子和两个人就能演出来。

[五秒书店戏](seedance-prompt-compiler/references/template-v9.6.txt)保留作克制表演和小数时窗的对照。林夏在第 2 秒停手，陈雨到第 2.3 秒才收声，信封始终留在林夏手里。根据剧情决定人物是走动、坐着做事还是静候回应。

## 少写重复材料

同版全剧规划复用，逐集深核当集和直接接缝，返修只复查受影响范围。同场共用一份空间图和状态表，镜头、动作、听者反应、微表情和逐句演法可按镜号合写在同一份导演设计里，见 [E03](examples/E03/plan.md)。已有独立文件继续沿用。只要执行稿时省去送模稿，只要重导同版冻结包时直接用 `export-episode`。仅查看现成稿件或核对时窗时可本地运行 `check` 和 `episode_rhythm.py`。

如需由模型另写一份送模稿，同时减少教程输入，可在**登记前**给新清单顶层设置 `"creation_rule_mode": "compact"`。它只从当段创作请求中再删去部分选机位、排演、建档与旧稿整理说明。项目原文、十五栏、需要时的送模指南、程序检查和外审规则均沿用原版。需要推敲表演、复杂调度、武打或舞蹈时用 `auto`。已登记的清单保持原样，改版用新 revision 和输出路径。

- 适用 v9.9-DIRECT。须整份绑定 `locked_script`、`episode_beats`、`location_map`、`director_design`。由创作者确认表演和分镜已批准，程序只能检查绑定结构。
- `series` 和 `compact` 缺上述整份依据、任一来源按行截取、旧版清单、声明上集交接、参考视频、混合音色或换声例外时退回 `auto`。另有独立送模稿表演措辞、两稿触发短语不同等情况时，`series` 也回到 `auto`。原有完整规则回退与哈希检查优先。缺图、缺实片、待批或冲突仍按原流程处理。
- 查看下方 `creation_rule_preview` 或 `creation_selection` 的 `mode` 和回退时的 `reason`。保留 `creation_receipt.json` 中的实际用量供对比。先用同一场试写，核实原话、音色、听者反应、持物和接缝再扩展范围。

## 每个 Clip 会读哪些规则

DIRECT 先校验[六份规则](references/G7_RULE_BINDINGS.json)的版本和 SHA256。默认 `series` 只保留核心执行约束，`auto` 沿用标准节选，`full` 读取全部绑定范围。锁稿、表演方案、音色档案和其他项目依据仍按绑定范围完整传入。G7 全审包保留六份完整规则。

| 本段条件 | 创作模型读取的内容 |
| --- | --- |
| `series` | 按已批方案直接写，保留原话与音色、动作因果、可见面、切点、景别及接戏，省去教程和独立送模写作请求。 |
| `auto` | 保留镜头选择、构图、动作因果、微表情、时间窗和跨段接镜。省去建档、归档、返修、空场制图等步骤及重复示例。 |
| 绑定完整 `director_design` 或 `location_map` | 分别省去整集结构示例或空间图建图步骤。仍核对播序、通路、遮挡与可见面。只绑定行段时保留相应步骤。绑定文件本身不表示所有提案已获批。 |
| 有发声事件 | 保留当句演法、固定音色原文、发声人及声源，覆盖画外、电话、心声和旁白。音色档案校验仍在创作前执行。 |
| `dialogue` 为 `[]` | 保留无词表演、环境声、动作声与字幕限制，省去逐句试声和音色行写法。清单与锁稿冲突时先核实。 |
| `assets` 为 `[]`，无素材索引和参考视频，来源均为已知文字资料 | 省去上传、映射与配音示例。仍禁止添加未绑定素材。其他情况保留素材规则，包括无对白的参考视频。 |
| `auto` 或 `compact` 另交 `model_prompt` | [送模指南](seedance-prompt-compiler/references/model-prompt.md)只取整理、切点与对照交付部分，另附四份来源的方法摘录。保留原句、语气、音色和触发动作。 |

要读取完整规则与送模指南，在登记前设置 `"creation_rule_mode": "full"`。显式指定 `rule_refs`、规则版本尚未复核或无词段仍有发声触发项时，程序退回原绑定范围。文件哈希不符会报错。旧冻结包不变。

**核对实际输入**　`check` 的 `creation_rule_preview` 和运行目录 `loaded_bindings.json` 的 `creation_selection` 都列出规则原文与选取后的字符数 `source_chars`、`sent_chars`。自动选择时，`handoffs` 列出用于省略上游步骤的整份依据类型。实际记录另含各文件省略的行号、所发摘要和单段请求字符数 `input_chars`。合写时实际请求长度看 `scene_request.input_chars`，原始请求、回复和回执存于组内首段，后段按 `scene_request.receipt` 和哈希引用。

`writer_usage` 按集统计本轮返回的写稿回执，`receipts` 按真实请求计，缓存命中是输入的子集，不能重复相加。缺用量报 `OPEN`，没有本轮回执时为 `{}`。该表不含失败前未返回的调用、规划、外审或视频用量。

例如[《合影》](examples/E04-01/manifest.json)默认选取 15,644 个规则字符，完整规则为 28,991 个字符。项目文件和送模指南另计。字符数不能直接换算成费用或生成速度。

## 外审包和修订兼容性

- 同集音色冲突会在创作前列出受影响的段号，修正来源后用新版本登记。外部门禁为 `FAIL` 时，`check` 返回非零退出码并列出 `failed_external_gates`。`deterministic_pass` 只表示文字检查结果。
- 每次 G7 外审交付以命令输出的 ZIP 路径与 SHA256 为准。同一份冻结输入重复导出会校验并复用原文件。不同版本分目录保存。若收到 `EPISODE_EXPORT_FAILED`，已冻结的合格片段仍在队列中等待外审。核对并恢复缺失或损坏的原始依据后，运行 `export-episode` 重试。批量重跑也会复核冻结稿的外审包，失败的集列入 `episode_export_errors`，暂停该集的画布候选。
- 首审、完整复审和定向复审的正式报告都要在顶层填写 `zip_sha256`，绑定收到的原始 ZIP。按照新格式重新导出并独立审查后再提交正式报告。旧报告可以保留原件，将需要跟进的意见另存为非正式清单。不要给历史结论补填新包哈希。
- 外部门禁证据 ID 可包含中文、字母、数字、下划线和连字符。文本证据用 `入口截图#L1` 这样的行号引用，二进制文件直接引用 ID。审查入口会按类型列出图片、音频和视频。
- 全审报告的逐镜 `ERROR` 必须对应本镜失败的检查项，涉及 G7-12 时核对失败的外部门禁。摘录行必须位于填写的候选栏目内。全稿问题使用 `__GLOBAL__`，镜号与时间窗均填 `null`。
- 使用 `image`、`audio`、`video` 类型的外部门禁证据时，创作端和回填端均须能在 PATH 找到 FFmpeg。程序会尝试解码一帧或一段音频。实际人物、音色、口型、字幕和同步情况仍需由独立审查者核对。纯文字流程无需安装 FFmpeg。
- 新建运行目录的标识包含登记库文件名、Clip ID 和修订号。同目录的两个登记库即使使用相同片段编号和修订号，仍各自保存运行证据。不要在冻结与重导之间重命名登记库。已有旧目录按原记录读取。
- 同一集的全审资料采用一致的规则版本与引用范围。不要把旧版局部摘取与全文绑定混用。同名发声人的固定音色需跨片段一致，获批例外按角色、版本、适用片段和时窗核对。对白单独标明发声窗，重复台词的跨切续声写在对应发声行。
- Shot IR 进入正式编译前，来源合同的 `approved_facts` 须覆盖 `/model_constraints`。已确认或锁定的 `duration.value` 填不超过 30 的正数秒数，须与镜头时间轴总长一致。变更画幅等参数后需重新取得对应批准。
- Shot IR 的摄影设计与来源齐全且符合编译条件时，编译器可生成 `PENDING_INDEPENDENT_REVIEW` 交接包。生成交接包后 `production_release` 仍为 `false`。

## 在本地检查

使用 Python 3.11 或更高版本。在仓库根目录执行以下命令。示例和回归测试均不发起模型调用。

```sh
python -m pip install -r requirements-media.txt
python tools/episode_rhythm.py examples/E03/E03-01.json examples/E03/E03-02.json
python tools/direct_pipeline.py check examples/E02-01/manifest.json work/door-check.json
python tools/direct_pipeline.py check examples/E01-01/manifest.json work/bookstore-check.json
python -m unittest discover -s tests -v
```

`episode_rhythm.py` 预期在 `framing_joins` 中列出“中景 → 近景”，并定位第 2–12 秒及 14–16 秒两处无词段。`LOCATED` 只表示能按表中的顺序计算书面时窗。[使用条件与 OPEN 说明](seedance-g7-reviewer/references/review-pack-export.md)中列有适用边界。 首段 10 秒是重点复核案例，末段 2 秒仍查是否空等。跨镜、跨场、跨 Clip 满 3 秒复核，超过 5 秒重点复核。每集另查首句有效人声、逐场零对白情况与逐句画面覆盖。

两个 `check` 示例预期 `errors=[]`、`deterministic_pass=true`、`decision=REVIEW_REQUIRED`、`production_release=false`。实际图片、声音、字幕等八项外部门禁尚无实证。检查结果中的 `fov_comparison.status=NOT_RUN` 表示没有提供 Shot IR 比对材料。

### 怎样检查表演

`offscreen_dialogue_visual_context_requires_review` 提醒复看带时码的画外台词。程序在起声镜中没找到与它同时的独立标时正文。这里可以写听者、物件或有意保持的空景。程序不能判断该行是否有效，镜头说明也可能被算入。跨切续声另由人工逐镜核对。旁白与心声不触发此项。

`review_required` 会为标准时间轴中的画内、画外台词提供定位。`delivery_only_position_requires_review` 表示括号里只有声源位置。`delivery_only_emotion_requires_review` 提醒复看只标“焦急地”等常见情绪的句子。`delivery_cue_missing`、`delivery_cue_negation` 和 `read_aloud_exceeds_window` 分别提示当句缺少约定读法、该读法可能被否定、实测用时超出书面时窗。`speaker_action_window_requires_review` 表示在本镜普通动作行及与该句发声重叠的标时动作行里均未找到说话人姓名。普通动作按镜头归属查找，不能证明精确同步。连续静止、跨句行动、只用身份称呼或旧格式都可能需要人工确认。出现姓名也无法证明人物真的在行动。参照[审查方法](G7审查writing-block.md)看整场。

若已有同场的新旧回片，先核对实际提交稿与素材版本，再按相同时段对照。静音看谁在推进事情、对手何时改变做法。只听声音，辨认谁在问、谁在回避、哪里从急切变成试探。最后带声核对停步、说话、口型和轮声是否接得上。保留实际时码。缺视频时只能判断文字中的设计。

## 接入自己的剧集

1. 参考[整集清单](examples/E03/E03-01.json)或[单段清单](examples/E02-01/manifest.json)建立独立目录。路径相对 manifest，源文件使用原始字节的 SHA256。锁稿用 `kind: "locked_script"` 绑定。批准设计、必要相邻段和素材表也需要实际绑定。独立文字空间图用 `location_map`，已有剧本或导演方案包含足够空间关系时直接复用。独立表演方案放在 `source_files`，标为 `kind: "acting_plan"`。仅填 `design` 备注会收到提示，正文不会进入创作。示例的 `final` 指向已存在的教学稿，只用于 `check`。正式创作需指定未占用的输出路径。
2. 首次设计只有允许范围时使用 `time_mode: "window"`。已有批准起止时使用 `time_mode: "exact"`。同一句话锁定出现两次时登记两个不同 ID。对白按清单顺序起声，允许同时开口和重叠。画面文字可写作“墙上的牌子写着「照相馆」”。实际对白另起一行标明时窗和说话人。`shot-01`、`S01` 和 `镜01` 指向同一镜，不能重复登记。
3. 只写文本可以在编译后停止。整集任务按[导出说明](seedance-g7-reviewer/references/review-pack-export.md)登记和冻结。`run` 需要已登录的 Codex CLI，会调用模型进行创作。G7 独立外审由另一个 ChatGPT 上下文完成。
4. 收到外审 JSON 后按[修订流程](references/external-g7-revision.md)建立意见索引。核对 `report_validation` 和证据边界，再按授权修订。`dialogue` 将原文、说话人、时间差异与 `performance_changes` 中的表演变化分开列出。程序不会给出生产发布批准。

DIRECT manifest 可用 `fov_comparison` 绑定同版资料。例如 `{"shot_ir":"shot-ir.json","compiler_packet":"compiled.json","design":"design.json","continuity":["segments.json"],"versions":["r0.json","r1.json","adjacent-r1.json"]}`。路径相对 manifest，前两项必填。运行 `check` 或 `run` 会将比对结论和输入绑定写入核验。未配置比对时显示 `NOT_RUN`。材料不全时保留 `OPEN`，发现冲突时标为 `FAIL`。

比对会核对片段、镜号、编译输入摘要和逐镜设计摘要，含焦点与景深。连续段的首段视场角须与 Shot IR 一致，后续变化需显式标记切镜或有意运镜。版本清单需包含当前片段的至少两个不同版本，另提供其他片段的记录以检查跨片段复用。实际影像仍需独立审查。

**公开仓库使用提醒**　项目锁稿、回片、语音、运行记录和外审 ZIP 留在项目私有工作区。外审包可能包含所列源文件全文及本地路径，提交审查前检查授权范围。上游资料保留各自的来源和许可说明。
