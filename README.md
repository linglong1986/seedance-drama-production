# Seedance 短剧导演分镜 Lite · Gemini 网页版

这项技能用于把剧本拆成分镜、检查接戏或局部改镜。短剧节拍、开场人声和跨集承接规则见 [short_drama.md](references/short_drama.md)。

## 导入或更新

将本分支的 [SKILL.md](SKILL.md) 和整个 [references](references) 目录放在同一个文件夹内，保留目录结构。打开 [Gemini 网页版](https://gemini.google.com/)，从侧栏进入「自定义 → Skill」。

- **首次安装**　选择「创建 → 上传」，上传该文件夹，检查名称为 `storyboard-seedance-lite`，再点「创建」。
- **已有旧版**　打开同名技能，选择「更多 → 替换 skill」，上传该文件夹并保存。只粘贴指令不会更新随附文件。

## 核对附件

在新对话中选中该技能，发送下面这段话。

> 只核对技能附件。请逐份打开随附的 5 个 Markdown 文件，按文件名列出一级标题，并列出 short_drama.md 的全部二级标题。读不到的文件单列，不要猜测。

核对结果应覆盖下表。若只读到技能主体，请检查是否一并上传了 `references` 目录中的 5 份文件。

| 随附文件 | 一级标题 |
| --- | --- |
| [acting_craft.md](references/acting_craft.md) | 表演主档与镜内表演 |
| [continuity.md](references/continuity.md) | 空间演算与接戏 |
| [ksr_principles.md](references/ksr_principles.md) | KSR Director Plus v5 · 35 条镜头语言原则 |
| [short_drama.md](references/short_drama.md) | 短剧节拍与分镜 |
| [storyboard.md](references/storyboard.md) | 现有剧本 → 导演分镜 |

剧本、已定分镜和项目参考图随任务在对话中提供。新做分镜缺少必需参考图时，技能先列出缺图与生图提示词。只查已有分镜无需补图。

Google 官方说明可查阅[导入第三方技能](https://support.google.com/gemini/answer/18977944?hl=zh-Hans)和[创建及管理技能](https://support.google.com/gemini/answer/17094296?hl=zh-Hans)。
