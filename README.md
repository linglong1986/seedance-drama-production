# Seedance 短剧制作 · v9.6 DIRECT

从锁稿和参考素材出发，依次完成空间设计、导演分镜、表演任务与逐 Clip 提示词。需要独立审查时，工具将同一集的冻结候选和依据汇总成一份 G7 外审包。

[技能入口](SKILL.md) · [规则审查与修订说明](RULE_AUDIT.md) · [十五栏示例](seedance-prompt-compiler/references/template-v9.6.txt) · [整集导出](seedance-g7-reviewer/references/review-pack-export.md) · [外审后修订](references/external-g7-revision.md)

## 用一场戏试用

将仓库检出到项目的 `.agents/skills/seedance-drama-production/`，使 `SKILL.md` 位于这个目录的根部。若下载 GitHub ZIP，请将解压目录的 `-main` 后缀去掉。也可直接在仓库中指定读取根目录的技能入口。

> 使用 $seedance-drama-production，读取 examples/E01-01/locked.md。先确认书店柜台的站位和信封去向，再写一个五秒 Clip。保留陈雨原话和 1.5–2.3 秒的发声窗。只交十五栏提示词和块外待验项。

可将结果与[参考稿](seedance-prompt-compiler/references/template-v9.6.txt)对照。林夏在第 2 秒停手，陈雨到第 2.3 秒才收声。两处时间分别约束动作与对白，信封始终留在林夏手里。

## 在本地检查

使用 Python 3.11 或更高版本。在仓库根目录执行以下命令。示例和回归测试均不发起模型调用。

```sh
python -m pip install -r requirements.txt
python tools/direct_pipeline.py check examples/E01-01/manifest.json work/example-check.json
python -m unittest discover -s tests -v
```

示例预期 `errors=[]`、`deterministic_pass=true`、`decision=REVIEW_REQUIRED`、`production_release=false`。实际图片、声音、字幕等八项外部门禁尚无实证。检查结果中的 `fov_comparison.status=NOT_RUN` 表示没有提供 Shot IR 比对材料。

## 接入自己的剧集

1. 参考[示例清单](examples/E01-01/manifest.json)建立独立目录。路径相对 manifest，源文件使用原始字节的 SHA256。锁稿、批准设计、必要相邻段和素材表需要实际绑定。示例的 `final` 指向已存在的教学稿，只用于 `check`。正式创作需指定未占用的输出路径。
2. 首次设计只有允许范围时使用 `time_mode: "window"`。已有批准起止时使用 `time_mode: "exact"`。同一句话锁定出现两次时登记两个不同 ID。
3. 只写文本可以在编译后停止。整集任务按[导出说明](seedance-g7-reviewer/references/review-pack-export.md)登记和冻结。`run` 需要已登录的 Codex CLI，会调用模型进行创作。G7 独立外审由另一个 ChatGPT 上下文完成。
4. 收到外审 JSON 后按[修订流程](references/external-g7-revision.md)建立意见索引。核对 `report_validation` 和证据边界，再按授权修订。程序不会给出生产发布批准。

**公开仓库使用提醒**　项目锁稿、回片、语音、运行记录和外审 ZIP 留在项目私有工作区。外审包可能包含所列源文件全文及本地路径，提交审查前检查授权范围。上游资料保留各自的来源和许可说明。
