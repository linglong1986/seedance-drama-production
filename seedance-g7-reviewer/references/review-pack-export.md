# 集级轻量 G7 外审包导出

本节默认描述首审和 FULL_G7。定向复审按[修订流程](../../references/external-g7-revision.md)执行，入口只指向 `schemas/g7_scoped_response.schema.json`。

每集交付一个 `E##_G7_轻量独立审查包.zip`。包内按 Clip/revision 组织全部冻结候选和依据，根目录 `g7_input_manual.txt` 汇总整集逐镜输入。G7 状态为 `G7=NOT_RUN`，等待 ChatGPT 独立审查。

## 播序、接镜和无对白区间

首审导出自动附带 `核验/episode_rhythm.json`。未做登记也可在技能根目录执行以下命令。只读取现成清单及候选，不启动生成。

```sh
python tools/episode_rhythm.py examples/E03/E03-02.json examples/E03/E03-01.json
```

[示例清单](../../examples/E03/E03-01.json)在 `source_files` 中绑定[整份集节拍表](../../examples/E03/beats.json)的路径、`kind: "episode_beats"` 和原始字节 SHA256，所有相关段使用同一版本。可继续把文字导演方案放在 `director_design`，单独的文字场景图放在 `location_map`。未提供结构化节拍表仍可照常创作和导出。

| 字段 | 用法 |
| --- | --- |
| `episode_id` | 跟当前集一致。 |
| `scope` | `episode` 对应整集，`excerpt` 仅指已选片段，从选段零点计时。 |
| `ending` | `serial` 连载，`closed` 闭合，未知用 `unknown`。只在掌握结尾时判断兑现。 |
| `edit` | `whole_clips` 表示完整片段按顺序无重叠直接拼接。替换、变速、摘音、叠化或重复调用选 `edited`，按实际剪辑表和带声粗剪人工核对。 |
| `clips` | 播放顺序的数组。每项填写唯一 `clip_id`、叙事任务 `function` 和观众判断变化 `audience_change`，过渡镜可写其衔接作用。 |
| `clips[].first_size`、`clips[].last_size` | 可选。分别为首镜起幅、末镜落幅，填写大远景、远景、大全景、中全景、全景、中景、中近景、近景、特写或大特写之一。表中只填景别，主体、边缘和衔接动作写入镜头。 |

### 接镜怎样核对

对 `whole_clips`，逐对比较前段 `last_size` 与后段 `first_size`。两项明确相同，登记会提示 `same_planned_shot_size`，相关段的 `check` 报错，`run` 在调用模型前停止。先请导演确认改动，更新节拍表和所有引用的 SHA256。旧表没填这两项仍可使用。

在【光学与景别】按镜号单独写一行。固定镜可写“镜01，双人中景，下沿到大腿”。推近可写“镜02，起幅中景，落幅近景，最后收到肩头”。送模稿把取景保留在相应镜号行。工具用清单中的首末镜号定位，不用机位角度猜景别。缺少明确景别、与计划不符或与相邻已知景别相同，均需复核。

播序一致且候选齐全时，`framing_joins` 列出执行稿的前段末镜 `out` 和后段首镜 `in`。逐项查看 `SAME_SIZE`（同景别）、`OPEN`（未能定位）和 `DIFFERENT_LABELS`（名称不同）。即使发声时码不足，仍可单看接镜。重剪、缺段或无可信播序时不推算接缝。G7-02、09 需要核实实际取景、方向、手位和表情是否接续。不同景别名称本身不能证明剪得顺。

### 无对白区间

`LOCATED` 时外审输入和索引按节拍表排列。工具按候选时间轴中明确单独标时的对白、旁白和心声求并集。电话对白按现场或画外声登记。计算首尾及跨段未覆盖区间，保留小数。`review_3s` 标记满 3 秒，`priority_over_5s` 标记超过 5 秒。重点段计入 `review_count` 并另计 `priority_count`。`review_10s` 只供旧版读取，不能作为筛选条件。无对白不表示没有声音。音色、节奏、口型和成片是否拖沓都需要真实媒体证据。

`OPEN` 表示缺少一致播序、候选缺失、重复版本、复杂剪辑或发声格式不足。结合 `reason` 查依据，不能用登记顺序或台词允许窗填空。明确绑定的节拍表损坏、散列不符、裁掉部分行、条目重复或缺失当前 Clip 时，先修正该输入。检验结果仅对应列出的候选哈希。修订包沿用的旧报告不证明新版本，新稿可重新运行并按修订流程作为补充证据提供。

### 编剧、分镜与 G7 共用的声画复核

- **开场另计。** 每集从第一帧到首句有效人声，列原句、说话人、声源、位置、作用和开口前必须完成的动作。首声仅填空时分记两处。首秒优先，超过 2 秒必试前移或同步，满 3 秒说明必要性，无必要就退修。超过 5 秒原则上退修，例外须说明人物变化、试缩短的损失、最短保留时间和复验结果。全程无有效台词按整集时长复核。首句作用、版本或时间未核时保留待核。
- **全程连续计算。** 从片头查到片尾，跨镜、跨场、跨 Clip 按播序合并有词的人物发声，重叠取并集。现场、电话、人物 OS 和 VO 均计。配乐、字幕、音效和无词哭笑不截断。满 3 秒复核，超过 5 秒重点复核。恰好 5 秒仍属普通复核。短段也查反复空等。逐场零对白检查另列全无台词和仅 OS／人物 VO 的场号，即使不足 3 秒也要查。连播另查上下集接缝，各集首尾仍单独算。
- **逐句核画面。** 纸稿列出原行和实际写明的同步、先入或延音，估时按上限触发。未写明的声画重叠只列为调整方案。分镜逐句标声源、发声起止、覆盖的 Clip、镜号和所见动作，跨切给出切点前后的原词及听者反应。单个动作窗、镜头时长、允许窗、字幕长度都不能证明声音覆盖。成片按同版实听重算。
- **保留或调整。** 逐段记前后两声、时间依据、画面发生的变化和取舍。能让观众看见选择的沉默可保留，写明再缩短会丢什么。无效等待先压重复操作或调整已有声音，不用填词过线。改动后重查前后两声、整集及直接接缝。遵守已锁原词、说话人、先后和时窗，超出权限的改动交编剧确认。

**读报告时核对以下证据。**

1. 整集 `opening.first_cue` 和 `first_voice_seconds` 定位首声候选。可在同版 `episode_beats` 顶层填人工核实的 `effective_start`（集内秒数，须在发声区间内，含起点不含终点）。核对 `effective_cues` 的说话人和作用，重叠时人工分辨。开场时间独立于 `gaps`。缺开头的片段不判整集首句。
2. `speech_coverage` 逐句列书面发声及与各镜的交集，`time_s` 使用集内时间，片段则用片段时间。对照候选画面与切点复核，镜号缺失或覆盖不全须回查。比如第 2–4 秒一句话在第 3 秒切到听者，分别查第 2–3 秒说话者的动作和第 3–4 秒听者听到哪一个词才有反应。
3. 整个 Clip 归属单一原场时，可为节拍表每条 `clips[]` 填原场号，如 `"script_scene": "3-1"`。同场多段共用场号。`zero_dialogue_review` 按场汇总无词和仅心声、人物旁白的候选。台词即使在画外起声也需按锁稿区分现场与人物 VO。跨场借声、单段多场、未填完整映射或仅看片段，回原稿逐场核，禁止把 Clip 数当场数。

## DIRECT 调度

先收集本集实际可用的全部 manifest，再登记本集任务范围。例如 E46-02 缺失时，可直接登记 E46-01 与 E46-03。

```text
python tools/direct_pipeline.py register registry.sqlite E46-01/manifest.json E46-03/manifest.json --group batch --episode-complete
python tools/direct_pipeline.py run registry.sqlite --clip E46-01 --revision E46-R1
python tools/direct_pipeline.py run registry.sqlite --clip E46-03 --revision E46-R1
```

`--episode-complete` 表示本集可用任务已登记齐全。实际只有一个可用 Clip 时也使用该参数。已登记任务可通过相同 manifest 再次登记以补记范围。新增 Clip 后重新确认范围。同一轮每个 Clip 只交一份基线。在同一库登记某段的 revision 即选定该版，历史冻结记录保留。一次登记不得为同一段指定不同版本。切换后重新确认本集范围，核对 `active_revisions` 和外审包索引。缺少实片或绑定的预排稿单列在 `预排/`，不得提交生成。程序等待范围内任务结束和可用候选输入齐备，再将集级 ZIP、清单及耗时报告输出到 `runs/episodes/E46/<冻结输入摘要>/`。以命令返回的 `path` 和 `sha256` 为准。同一版本再次导出先核验已有文件，输入变化时保留原版。

单 Clip 运行目录保存冻结执行词、核验及手动输入等运行证据。每集最终 ZIP 统一使用集标识命名。用户已授权连续多集时，导出一集后继续下一集，直至范围末集完成。

已有同版 DIRECT 冻结输出时，可直接导出，跳过模型创作。若某段已冻结而集级检查失败，运行结果为 `EPISODE_EXPORT_FAILED`，登记库中的该段保留 `G7_PENDING`。恢复同版依据后可重试导出。镜头清单、来源或规则范围确实改变时，另建修订版本。

```sh
python tools/direct_pipeline.py export-episode registry.sqlite --episode E46
```

新生成的 Clip 输入按路径、SHA256 和适用行范围引用包内公共规则，历史输入中相同的嵌入规则段只在整集 manual 汇总一次。每个 Clip 的候选、源、接缝和独立核验绑定均保留。

## 独立打包入口

已有冻结资料可用显式 JSON 清单调用同一导出器。

```text
python tools/g7_review_pack.py package-spec.json
```

清单字段包括 `episode_id`、`clip_ids`、`episode_complete: true`、`writing_block`、`output_zip`、`text_only` 和 `files`。`clip_ids` 列出本集实际可用的冻结 Clip。`output_zip` 文件名为 `E##_G7_轻量独立审查包.zip`。调用前收齐本集范围内资料。

每个声明的 Clip 仅包含一份正式候选，独立清单使用 `候选/<Clip>/<revision>/正式执行词.txt`。定向复审必须包含同版 DIRECT 上下文与问题索引。导出前会核验候选范围、规则、证据目录与实际媒体。将每次不同的独立交付写入新目录。

首审、全审及定向复审报告在顶层填写收到的完整 ZIP 文件的 `zip_sha256`。包外校验单的 `zip.sha256` 可供对照。每条正式问题只填写在 `reviews[].response.findings`。

每条文件记录提供可读 `source`、唯一相对 `archive_path`、用途 `purpose`、布尔值 `required` 和可选的 `kind`。`files` 中必须包含根目录 `g7_input_manual.txt`。正式执行词、锁稿、导演和表演依据、必要素材映射、历史问题与裁决、跨段接缝、版本绑定均按本次必要范围列入。图片、音频、视频按实际核验需要显式列出。含媒体或标记为 `binary` 的附件时设置 `text_only: false`。仅含文字时可声明 `text_only: true`。审查入口列出随包提供的媒体，实际绑定仍需独立核验。

导出器自动加入根目录完整 `G7审查writing-block.md`、六项同版哈希绑定维护规则、规则清单、覆盖矩阵、Reviewer 合同及两份 response schema。`schemas/g7_episode_response.schema.json` 用于整集响应，其中 `reviews[].response` 使用 `schemas/g7_response.schema.json`。每个 Clip 保留逐镜专业审核粒度。

新包 `依据/<Clip>/<revision>/loaded_bindings.json` 的 `creation_selection` 仅记录创作模型收到的规则范围。`omitted_lines` 按原文件行号从 1 计，含首尾。以输入文本统一换行后的 UTF-8 字节核对 `sent_sha256`。外审仍按完整 `rules` 和 `ruleset_sha256` 查阅原文，跨段接镜、台词及声音门禁按实际依据检查。旧包没有该记录时保留原有证据。

## 文件清单与完整性

复制前生成 `FILE_MANIFEST.csv`，记录每个成员来源、用途、必要性、类型、大小及源 SHA256。复制后填写归档 SHA256。`SHA256SUMS.txt` 记录包内成员 SHA256、大小和 CRC32。压缩后逐成员重算 SHA256、比较 ZIP CRC 并核对成员集合。

`SHA256SUMS.txt` 自身的 SHA256 通过外置清单记录，其 ZIP CRC 在归档核验中检查。ZIP 旁交付完整 writing-block、文件清单、SHA256 清单、`SHA256SUMS_EXTERNAL.json` 和 `PACK_TIMING.md`。耗时分别记录打包前准备、文件复制、图片处理、SHA256 清单生成、压缩、哈希与 CRC 核验以及总耗时。
