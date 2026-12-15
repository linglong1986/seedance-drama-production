# DIRECT 交付与授权范围

## 选择入口

| 本次任务 | 从哪里开始 | 停止条件 |
| --- | --- | --- |
| 分析参考成片、构图或剪辑 | 按[看片与分镜方法](../seedance-director/references/framing.md)核实画面与声音 | 给时间码、取景、切镜判断及可迁移建议，注明取样范围 |
| 只做空间图、导演方案或表演 | 核对所需上游依据，进入主入口对应阶段 | 交所需方案，标明提案与未决项 |
| 只写或精修视频提示词 | 锁稿与已批准设计，按主入口制作流程 | 每 Clip 一份正文，按交付要求选稿，后期说明及待验项另列 |
| DIRECT 批量创作、冻结和外审交付 | 先绑定本集实际可用任务，再登记、创作与校验 | 每集一个 ZIP，G7=NOT_RUN |
| 已有冻结稿或外审报告 | 同版直接导出，收到意见则按下文修订 | 只交本轮授权范围。不得自审、自批或自动重跑 |

缺上段实片、接镜未绑定或验收未通过时，只交预排稿。整集外审包将这类稿件放在 `预排/` 下，索引标明 `DRAFT`、`submission_allowed=false` 和原因。完成绑定后以新修订重新编译，保留原冻结记录。提交前仍须核实当前回片、素材和授权。

## 使用哪套规则

- 以本次授权、版本与锁稿为准。分析保留原件，编译沿用批准设计。列明冲突，获准改稿才另建 revision，保存原件与裁决。
- 按[绑定清单](../references/G7_RULE_BINDINGS.json)核对六份规则。DIRECT 按[本段条件](../README.md)选取创作原文，需完整规则可设 `"creation_rule_mode": "full"`。G7 全审读全文。历史资料按需追溯，示例设定不带入项目。
- 缺关键依据或入口无法执行时，只暂停受影响片段，列明缺口交上游。素材核听、入口与回片未验时在正文外标 OPEN。

批量提示词按[分集交接](episode-production.md)逐集逐段写，待补段单列。视频按[多组并行、组内串行](scene-continuity.md)执行。每组独立维护接镜进度，按实际播序合并交付。同场拆段的送模稿先查[串行接戏与字幕交付](serial-delivery.md)。文字冻结和外审包不解除上段实片依赖。单段与批量均只在 `FIRST` 或 `FRAME_BOUND` 时提供送模绑定。场景未核实或缺接镜帧只交草稿。回片交付按章集列原片直链，视频不打包。外置字幕、下载解码记录和复查项单列。原片有画内字幕或字幕轨判不合格并交人工，疑似或未查先挂起。禁止自动抽接镜帧、推进下段或计入合格交付。

## 交付与复核

默认交[十五栏执行稿](../seedance-prompt-compiler/references/template-v9.7.txt)。用户要直接发给 Seedance、送模稿或按官网优化时，先完成十五栏，再按[送模指南](../seedance-prompt-compiler/references/model-prompt.md)另写。只合并重复，保留行动、听者反馈、切点、原话及声音。只要送模稿就只展示该稿，需要对照则分开并标明提交稿。登记前可按 Clip 选 `"delivery": "model_prompt"`，有 `performance_cues` 时核对 `review`。

**DIRECT 批量任务**　入口为 `tools/direct_pipeline.py`。新清单用 `v9.9-DIRECT`，兼容 v9.8、v9.7、v9.6、v9.5.3 的 DIRECT 清单，原绑定逐项核对。历史图片映射正式使用前按[资产指南](asset-guide.md)核实来源、批准职责和当前有效版本。按[接入说明](../README.md)将锁稿、空间图、导演、表演与接缝依据绑定到 `source_files`，核对 SHA256。只填 `design` 不会带入正文。数值 FOV 须有设计依据，有 Shot IR 时登记同版编译包。

**冻结与外审**　按[集级导出说明](../seedance-g7-reviewer/references/review-pack-export.md)收齐本集可用清单，`register --episode-complete` 登记后逐段创作和冻结。同版已冻结用 `export-episode`，不同版不拼接。每集一个 ZIP，核对成员哈希、CRC、根目录手册与接镜报告。区分首审、完整复审和定向复审。导出保持 `G7=NOT_RUN`，交独立 ChatGPT 按[G7 阶段](../seedance-g7-reviewer/STAGE.md)逐镜只读审查一次。连续多集按授权范围继续，外部门禁依实证验收。

**修订**　按指定文件、Clip 和 revision 绑定原稿，回片问题记录实际时码。按[修订流程](../references/external-g7-revision.md)建索引、逐条处置、核对原话与表演变化、回归并打包。修订稿待独立复核，旧任务保留原安装与冻结包，禁止替换旧哈希。
