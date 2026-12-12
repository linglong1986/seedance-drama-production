# 集级轻量 G7 外审包导出

本节默认描述首审和 FULL_G7。定向复审按[修订流程](../../references/external-g7-revision.md)执行，入口只指向 `schemas/g7_scoped_response.schema.json`。

每集交付一个 `E##_G7_轻量独立审查包.zip`。包内按 Clip/revision 组织全部冻结候选和依据，根目录 `g7_input_manual.txt` 汇总整集逐镜输入。G7 状态为 `G7=NOT_RUN`，等待 ChatGPT 独立审查。

## DIRECT 调度

先收集本集实际可用的全部 manifest，再登记本集任务范围。例如 E46-02 缺失时，可直接登记 E46-01 与 E46-03。

```text
python tools/direct_pipeline.py register registry.sqlite E46-01/manifest.json E46-03/manifest.json --group batch --episode-complete
python tools/direct_pipeline.py run registry.sqlite --clip E46-01 --revision E46-R1
python tools/direct_pipeline.py run registry.sqlite --clip E46-03 --revision E46-R1
```

`--episode-complete` 表示本集可用任务已登记齐全。实际只有一个可用 Clip 时也使用该参数。已登记任务可通过相同 manifest 再次登记以补记范围。新增 Clip 后重新确认范围。同一轮每个 Clip 只交一份基线。需要保留多个成功 revision 时，使用另一登记库或修订流程，避免任意挑选底稿。程序等待范围内任务结束和可用候选输入齐备，再将集级 ZIP、清单及耗时报告输出到 `runs/episodes/E46/`。

单 Clip 运行目录保存冻结执行词、核验及手动输入等运行证据。每集最终 ZIP 统一使用集标识命名。用户已授权连续多集时，导出一集后继续下一集，直至范围末集完成。

已有同版 DIRECT 冻结输出时，可直接导出，跳过模型创作。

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

每条文件记录提供可读 `source`、唯一相对 `archive_path`、用途 `purpose`、布尔值 `required` 和可选的 `kind`。`files` 中必须包含根目录 `g7_input_manual.txt`。正式执行词、锁稿、导演和表演依据、必要素材映射、历史问题与裁决、跨段接缝、版本绑定均按本次必要范围列入。图片按实际核验需要显式列出。纯文字包通过 `text_only: true` 明确声明实际图片绑定未验证。

导出器自动加入根目录完整 `G7审查writing-block.md`、六项同版哈希绑定维护规则、规则清单、覆盖矩阵、Reviewer 合同及两份 response schema。`schemas/g7_episode_response.schema.json` 用于整集响应，其中 `reviews[].response` 使用 `schemas/g7_response.schema.json`。每个 Clip 保留逐镜专业审核粒度。

## 文件清单与完整性

复制前生成 `FILE_MANIFEST.csv`，记录每个成员来源、用途、必要性、类型、大小及源 SHA256。复制后填写归档 SHA256。`SHA256SUMS.txt` 记录包内成员 SHA256、大小和 CRC32。压缩后逐成员重算 SHA256、比较 ZIP CRC 并核对成员集合。

`SHA256SUMS.txt` 自身的 SHA256 通过外置清单记录，其 ZIP CRC 在归档核验中检查。ZIP 旁交付完整 writing-block、文件清单、SHA256 清单、`SHA256SUMS_EXTERNAL.json` 和 `PACK_TIMING.md`。耗时分别记录打包前准备、文件复制、图片处理、SHA256 清单生成、压缩、哈希与 CRC 核验以及总耗时。
