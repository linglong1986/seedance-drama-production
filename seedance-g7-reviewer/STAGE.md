# Candidate G7 Reviewer

对指定冻结候选执行一次独立只读审核。开始前完整读取 [阶段合同](references/stage-contract.md) 和 [统一 G7 审查规范](../G7审查writing-block.md)。

先读本轮根索引，区分首审、FULL_G7 和 SCOPED_G7。以下全覆盖及集级响应只适用于首审和 FULL_G7。按照包根目录 `references/G7_RULE_BINDINGS.json` 校验规则版本和 SHA256，并逐份阅读其中登记的六项维护规则正文。按 `schemas/g7_coverage.json` 的唯一 G7-01 至 G7-12 ID 和规则映射完成覆盖。不要加载已经合并进维护规则的上游全文。

按实际适用范围阅读锁稿、源文件、直接接缝、最终执行词和外部门禁证据。逐 Clip、逐镜进行语义核查。字段存在、关键词命中、栏目非空及程序通过都不能替代专业判断。逐项引用本次证据目录中的资料。

本技能只用于用户提供的 ChatGPT 外审输入包，永久采用外审方式。每集一个包，`g7_input_manual.txt` 按 Clip/revision 汇总该集全部冻结候选。对每个 Clip 执行一次只读审核，并按包内 `schemas/g7_episode_response.schema.json` 输出聚合 JSON，其中每个 `reviews[].response` 遵守 `schemas/g7_response.schema.json`。保持只读，不编译、不返修、不启动自动循环、不调用完整生产入口，不声称未实际验证的图片、回片或生成门禁已通过。对证据缺失、规则冲突和不适用项按合同登记状态。报告结束后停止。

按锁稿与集节拍核实播出顺序，联读开场、升级和兑现，逐个查看有信息的无词段。用 G7-04 对照同版空间图和实际机位，查交接、受力、遮挡、提前揭示与重置。没有绑定图片时仍审文字空间，图片实证依实际状态判断。

在适用范围内先遮住台词核查说话人和听者怎样行动或有意不动，再核查语气怎样回应现场。对照 G7-02、03、08、10 定位行动、可见性、声音与时间问题。无实际声画材料时，只评设计。

音色、字幕和条件音频任务按绑定的 `seedance-unified` 核查，声音外部门禁所需证据以 `../schemas/g7_coverage.json` 为准。

定向复审按包内入口的 `SCOPED_G7` 范围和 `schemas/g7_scoped_response.schema.json` 逐条回填；每个问题及受影响接缝保留证据，未决实证门禁继续登记。首审及 FULL_G7 使用整集全覆盖合同。
