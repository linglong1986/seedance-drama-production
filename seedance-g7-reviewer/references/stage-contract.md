# Candidate G7 阶段合同

本合同与根目录 `G7审查writing-block.md` 配套使用。writing-block 定义审查语义和覆盖标准，本文件定义执行顺序、状态迁移和停止条件。

## 先选范围

首审及 FULL_G7 执行本合同的全覆盖要求，按集级 schema 输出。SCOPED_G7 按包根索引的在审版本、问题及关联影响执行，仅使用 `schemas/g7_scoped_response.schema.json`。沿用 Clip 保留绑定。嵌套旧包的范围及回填格式不覆盖本轮。只读、证据和停止要求始终有效。

## 输入与权限

审核对象须绑定集内每个 Clip、revision、正式执行词 SHA256、必要锁稿源和直接接缝、时长与镜头合同、素材映射、历史问题、确定性结果、适用规则正文及其版本和 SHA256。G7 永久采用 ChatGPT 外审。DIRECT 按每集一个轻量 ZIP 导出，包内按 Clip/revision 分目录收纳全部已冻结候选和依据，根目录 `g7_input_manual.txt` 汇总整集逐镜输入。先登记本集实际可用的全部任务并以 `register --episode-complete` 确认范围，任务结束后汇总集级包。缺号按实际清单跳过，单个可用 Clip 的集也使用集级包。包须含完整 writing-block、集级和 Clip 级 JSON response schema 及哈希清单，状态为 `G7=NOT_RUN` 并等待用户在独立 ChatGPT 上下文审查。

Reviewer 只读执行一次。不修改被审对象，不调用创作或返修入口，不接受创作自评作为证据，不为追求 PASS 启动循环。同版 CLI 重试只作为传输重试，不产生第二份正式裁决。

## 专业规则和覆盖

创作与 G7 共用绑定清单中的规则版本、来源和 SHA256。逐项阅读绑定的维护规则正文及 G7 合同。审核 ID、规则映射、状态和外部门禁清单以 `schemas/g7_coverage.json` 为唯一数据源。

对每个 Clip 登记 G7-01 至 G7-12。G7-01 至 G7-11 对每个实际镜头逐项核查。G7-12 按实际外部门禁逐项核查。可信确定性检查可复用其同版结果，只证明明示的结构和事实，不得据此推断专业质量。

## 五态合同到全审三态的映射

下表描述全审裁决的业务含义。当前外审工具仅核验响应并生成意见索引，不会自动把外审结果写回 SQLite，表中流转状态供项目登记使用。

| 原裁决 | Candidate 域或门禁状态 | Candidate 总裁决 | 注册流转 |
|---|---|---|---|
| PASS | 适用审核项有证据且通过 | PASS | AWAITING_ACCEPTANCE |
| FAIL | 有证据支持的违规项 | FAIL | FAILED |
| REVIEW_REQUIRED | 必要文本、规则、源材料或判断未解决 | REVIEW_REQUIRED | AWAITING_ACCEPTANCE，保留待验 |
| OPEN | 文本审核域 OPEN 时总裁决 REVIEW_REQUIRED；G7-12 外部门禁 OPEN 可与文本 PASS 并存 | 按左栏规则 | AWAITING_ACCEPTANCE |
| CONDITIONAL | 将未满足条件记在对应域理由，域状态为 REVIEW_REQUIRED | REVIEW_REQUIRED | AWAITING_ACCEPTANCE |

`REVIEW_REQUIRED` 不自动变成 PASS 或 FAIL。`OPEN` 不自动关闭。`AWAITING_ACCEPTANCE` 不代表生产发布。注册器固定 `production_release=false`。不新增第四、第五种注册状态，也不改变旧记录。

## 输出和停止

ChatGPT 外审响应按本轮 schema 及可用证据交叉校验，缺少同版依据时登记待核。登记时保存输入包 ZIP SHA256、候选及规则绑定和外审响应 SHA256。Reviewer 输出一次 JSON 审查结果。全审报告需要覆盖矩阵、逐镜摘要、证据定位、问题闭环表、外部门禁、限制及停止声明。

每条问题给出稳定 issue_id、域、Clip/revision、镜号/时间/栏目和候选定位、源与规则依据、实际问题、最小修复目标、允许范围、关联影响、回归检查及复审级别。问题保持 OPEN。Reviewer 不输出完整替换稿，不自行批准修订。

新修订由 Master 基于冻结基线和授权 issue_id 创建并绑定新哈希。按影响范围选择机械复核、定向独立复审或完整 G7。不能可靠限定影响时由审核人建议完整复审，返修端须按已授权范围执行。当前 Candidate 修复调度器若不支持定向补丁，该缺口单独记录，不扩大本次调度范围。每个冻结 Candidate 最多一次正式 G7，结束后停止。

缺少规则或源证据时不得声称覆盖完整。纯文字包明确实际图片绑定未验证。未运行的 CLI/Agent 或未取得的外部门禁证据标记 OPEN 或 NOT_RUN，不得伪造会话 ID、隔离状态或审核结果。

声音核验读取同版统一执行规范。G7-08 从时间轴提取有词者，检查声音栏与送模稿是否逐人仅列一次、逐字一致。纯听者不列，画外、电话、心声或旁白有词即列。核对本句语气与固定音色是否相容，音频只取批准用途，混合参考逐人查源区间。声音门禁按覆盖清单绑定实际音频、角色映射、音色核验和声音核验记录，逐角色检查身份及跨 Clip 连续性。纯文字包的实际音色绑定保持 OPEN。
