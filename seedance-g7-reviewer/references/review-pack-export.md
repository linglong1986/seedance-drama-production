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

`LOCATED` 时外审输入和索引按节拍表排列。工具按候选时间轴中明确单独标时的对白、旁白和心声求并集。电话对白按现场或画外声登记。计算首尾及跨段未覆盖区间，保留小数。`review_10s` 标记至少十秒的区间，短而空等的段落也需人工核对。无对白不表示没有声音。音色、节奏、口型和成片是否拖沓都需要真实媒体证据。

`OPEN` 表示缺少一致播序、候选缺失、重复版本、复杂剪辑或发声格式不足。结合 `reason` 查依据，不能用登记顺序或台词允许窗填空。明确绑定的节拍表损坏、散列不符、裁掉部分行、条目重复或缺失当前 Clip 时，先修正该输入。检验结果仅对应列出的候选哈希。修订包沿用的旧报告不证明新版本，新稿可重新运行并按修订流程作为补充证据提供。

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
