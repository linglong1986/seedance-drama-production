# 全剧视觉资产设计与管理

全剧统一规划完成后，先登记身份、声音对应关系、服装与时空状态，按当前任务自动读取对应资料。所有生图与改图只用 GPT，包括人物、服装、生物、空景、道具、关键帧。无需用户选择路由。输出回到同一个 asset_index。此目录由主 Skill 调用，无独立触发入口。

## 从视频编译退回时

接收[第一阶段的缺图任务](../references/compile-preflight.md)，按对象、年龄、造型、视面、职责和版本合并同一缺项，保留所有受影响段号。先查库和文件，能复用的图只补验、补绑。缺失、退役、错版、待审分开处理。文件丢失先找回原件并核对摘要。不可直接把未验图登记为获批图。

确需制作时进入下表对应项，直接交付设计与生图提示词，不止列出“缺图”。按授权继续 GPT 生图、核图、待批、登记、绑定。人物缺母图先按[大头照](templates/headshot.md)处理，核准后再做四宫格。需要空景先回 Locations 做空间设计。实片接镜帧须由[上一段验收原片](../references/serial-delivery.md)取得，禁止另画。复核 [bind 映射](../references/asset-guide.md)后通知原段恢复编译。制图提示词、模板、母图和制作历史留在资产阶段。

**每次人物四宫格只有一个图像输入**，即本角色本年龄阶段已审批的大头照母图。A、B、换装、局改、返工、跨集重做完全相同。母图只留在项目库，禁止作为正片、关键帧或 Clip 参考。缺母图时可以交设计稿、待填模板和缺项，不能交可执行的四宫格任务。

| 委托 | 只读需要的材料 | 交付边界 |
| --- | --- | --- |
| 全剧清点、文字档案 | [统一规划](../references/series-planning.md)、[资产清单](templates/inventory.json) | 给事实、推断、提案、未知与出处 |
| 人物设计、定妆照 | [人物档案](references/character-design.md)、[大头照模板](templates/headshot.md) | 先确认身份，登记母图 |
| 沿用已批 A 版四宫格 | [总则](references/character-four-grid.md)及 [A](templates/grid-A.json) | 仅在指定 A 时沿用 |
| 默认人物四宫格、转绘或右下放大去头 | [总则](references/character-four-grid.md)、[转绘](references/character-redraw.md)及 [B](templates/grid-B.json) | 先确认母图资格和不可见项 |
| 造型或生物 | [服装](references/costume-design.md)或[生物](references/animal-character.md) | 分离造型、状态和固定标记 |
| 场景 | 回[Locations 空间设计](../seedance-location-designer/STAGE.md) | 默认文字。明确要求制图才读[单张空景登记](references/scene-plate.md)。复杂路线可用[俯视核对](references/location-reference.md) |
| 物件、车辆、信息 | [道具](references/prop-design.md) | 只绑定实际可见面 |
| 已批镜头的关键帧、重绘 | [静帧](references/cinematic-still.md) | 只交所选瞬间 |
| 材质、清洁问题 | [表面响应](references/material-lighting.md)、[风险词和负面约束](references/negative-prompt-hygiene.md) | 按表面和风险取对应条目 |
| 登记、导入、升级、验收 | [质检](references/asset-quality-control.md)、[操作指南](../references/asset-guide.md) | 交版本、证据和受影响段落 |

**权限和状态**　设计、提示词、实际制图分开。只写提示词时不发图像请求。已有资产先查角色、版本、职责、授权、视图与文件，合格则复用。明确要求生图时，用 GPT 直接生成。人物制表提交 grid 生成的 prompt 和唯一 image_inputs 文件，禁用最近图片、自动跟图及其他参考。新建与转绘默认 B，返工沿用批准版式，明确要求右下放大去头时用 B。右下正身整体等比放大，上沿切在锁骨下方，头、脸和颈部全部在画外，保留可见领缘至完整鞋底。构图样例不得随请求发送。GPT 生图不可用或无法隔离旧图时保留文字稿，说明未出图，不切换平台。每次先列检查点，再读取实际成图记录结果，失败只修有问题的版本。正式片段只读取选定的映射，省略本模块。
