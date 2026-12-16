# 编译阶段交接

编译前先复核[第一阶段全局结论与本段应备图片](../../references/compile-preflight.md)。缺全局结论回全剧规划，缺少必需参考图回[参考图设计与生成](../../seedance-asset-designer/STAGE.md)。核图、批准和绑定后再编译，禁止用空上传表推断纯文字。制图由主 Skill 调度，独立编译上下文仅接收本段资料。

上游交付锁稿、Location Map、批准的 DirectorPlan、ActingPlan 和实际素材映射。有 Shot IR 时核对同版编译包。其 `coverage_manifest` 是证据分类，不能直接当作模型栏名。说话人和听者的策略写入「角色表演任务」，身体行动、触发与结果写进同一时间轴。语气写在原句前，与动作按各自的时间窗并行。风格映射到「成像基调」，字幕策略和格式映射到「输出设置」。

核对[角色音色与试声](../../seedance-acting/references/voice.md)。按时间轴列本段发声人，逐字继承批准音色，同人多句只列一次。素材用途放【参考素材】，本句语气放在时间轴台词之前，固定音色与声源处理分行放【声音】。没有台词的听者不填音色。

## 适用版本

- 执行原稿使用[十五栏模板](template-v9.7.txt)和[项目合同](../../direct-core/项目锁稿与批量质量合同.md)。[编译指南](writer-v9.7.md)补充可见动作、素材、剪切和光学的表达方法。
- 官方规则采用[维护版](../../direct-core/Seedance统一执行规范.md)绑定的 sd25-pe 0.1.1。网页增量按[核读记录](official-guide-audit.md)追溯。生成前核对当前入口，不自动替换已绑定版本。
- 按[表演与模板对照](template-v1.2-en-notes.md)选用表演任务、[原始 Writer](seedance-prompt-writer.source.md)的画面写法和 v1.2 英文原稿的衔接方法，[中文译稿](template-v1.2.txt)供同源对照。人物、动作、画幅、时长、镜头参数、素材、英文栏序和示例对白均不作为当前项目默认值。

### Compiler 权限

Compiler 只负责：

- 接收批准的 DirectorPlan。
- 接收批准的 ActingPlan。
- 读取 Location Map。
- 读取素材映射。
- 有 Shot IR 时读取对应版本。
- 应用 Prompt Writer。
- 应用 v9.9 沿用的 v9.7 十五栏模板，跨段编译参见[两段式示例](../../examples/E03/plan.md)。
- 应用已批准的 sd25-pe。
- 输出每个 Clip 的完整独立执行提示词。

禁止：

- 重新编剧。
- 重新设计镜头。
- 擅自改变人物动作。
- 修改表演任务。
- 改变锁稿对白。
- 删除必要摄影信息。
- 擅自改变素材绑定。
- 为追求语言流畅而改变专业含义。

输出：

`CompilerOutput`

每个 Clip 保留一份完整独立的十五栏执行稿。需要[送模稿](model-prompt.md)时单独整理，保留原稿作为审查依据。

---
