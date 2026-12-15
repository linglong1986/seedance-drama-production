# 安装与实用操作

解压 ZIP，把完整的 `seedance-drama-production/` 放到客户端的 Skills 目录。Codex 个人目录通常是 `~/.agents/skills/`。旧版先移到扫描目录以外单独保留。只启用根目录的生产 Skill，保留其内部引用目录。项目锁稿、图片、声音和登记库放在单独的私有项目目录。重新加载技能后，可直接用中文委托。

> 使用 $seedance-drama-production 通读全剧，先交人物、声音、场景和道具清单。给主角写大头照定妆提示词，暂不出图。

> 角色 CHAR-001 的工作服换成批准的冬装。重新从本年龄版大头照母图制作四宫格任务，左下完整背身、右下放大去头，只给提示词与核对清单。

> 本场沿用原版 Locations，先做文字空间图。按第一集节拍核对上一集末态、机位、听者反应和固定音色，逐段编译，导出本集 G7 外审包。

下列命令从 Skill 根目录运行，需要 Python 3.11+，依赖见 [requirements.txt](../requirements.txt)。Pillow 用于图片解码检查和模拟测试。音视频登记需要 PATH 中有 FFmpeg 和 ffprobe。回片验收和完整回归用 `python -m pip install -r requirements-media.txt` 安装含 OpenCV 的依赖。所有 visual_assets 命令均为本地文件操作，零模型调用。用 [E03 案例](../examples/asset-flow/README.md) 可直接试跑。示意文件名 `project/` 指你的项目，在实际工作中换为相应路径。

## 1　文字设计

从 [inventory.json](../seedance-asset-designer/templates/inventory.json) 建项目索引，用 [profiles.json](../seedance-asset-designer/templates/profiles.json) 取需要的字段。空字段留空。示例人物最小条目如下，放在 entities 下。批准前不要填写 approved_looks。

```json
{
  "CHAR-001": {
    "name": "乔宁", "type": "character", "voice_profile_id": "CHAR-001",
    "masters": {}, "approved_looks": {"work-v1": "炭灰短外套，袖口及腕，黑色布鞋。"}
  }
}
```

```sh
python tools/visual_assets.py roles seedance-asset-designer/templates/design-refs.json
python tools/visual_assets.py audit examples/asset-flow/asset_index.json
```

roles 只划分前期参考职责。双图的第一张只供脸、发型、头饰，第二张只供体型、衣物、鞋袜和指定配件。制表阶段仅提交当前母图。所有制图均直接用 GPT，不提供平台选择。场景按 Locations 七段式执行，只制作单幅空景。Clip 和 G7 不加载本模块的制图提示词。

## 2　登记母图和制表

按 [master-record](../seedance-asset-designer/templates/master-record.json) 写记录。媒体放在项目索引同目录或其子目录。先用 checks 取空检查表。实际看图后，填 reviewer、method、checks、sha256 和批准出处。记录以新 ID 和版本追加。上个索引原样保留。已批准母图登记时更新同人物同年龄的 masters，并在新索引中将原母图及已批准的衍生项标为 RETIRED。每个项目使用独立的目录。登记获批母图会在同目录原子更新隐藏文件 .seedance-active.json，按人物和年龄阶段跟踪有效版本，务必与整个项目一起备份、迁移。旧索引中已替换的母图及其下游不可再用于生成、绑定或重导，已导出的历史包仍可离线复核。

```sh
python tools/visual_assets.py checks project/head.json
python tools/visual_assets.py register project/index-00.json project/head.json project/index-01.json
python tools/visual_assets.py grid project/index-01.json CHAR-001 work-v1
```

新建和转绘默认使用 B。上排是正脸和约 25° 侧脸。左下为完整背身，右下正身整体等比放大，画面从锁骨下方到完整鞋底，头、脸和颈部均在画外，左右各留约 15% 或更多。两格还原到同一倍率后对比身体比例，禁止拉长。B 的光色按本次 --light、同造型上次批准值、角色或全剧 style.grid_light 依次取值，无指定时为中性白。年龄阶段用 --age，默认 default。已有同一母图和造型的获批版式时自动沿用。旧项目明确需要左下正身、右下背身时设 --mode A。已有 A 版需按新构图重做时设 --mode B。版式不影响生图服务。

grid 输出固定为 GPT Image，恰好一项 image_inputs、禁用历史、制表 prompt、检查点、验收目标和 record。只要提示词时在此停止。出图时核对 SHA256，只将 prompt 和唯一的母图文件送入一次全新的 GPT 请求。不能保证隔离时不出图。返工重新跑 grid，不能附旧宫格、样图或其他图片。制表不会自动批准或上传。

用 record 作为制表资产记录的基础，补齐 id、visual_version、source_refs、approved_attributes、file_path、approval_status、approval_refs 和 quality_report。单格另建 character_panel，只填一个父级宫格 ID、对应 parent_sha256、相同 appearance_variant 及 panel 原始标签，按面部或服装职责单独验收。面板权限须为父图 approved_attributes 的子集，例如只批准外观的整图不得通过裁脸取得身份职责。母图本身不可做面板。示例字段见 [专项测试](../tests/test_visual_assets.py) 的 make_sheet 和 test_entry_and_panel。

| 字段 | 填写方式 |
| --- | --- |
| id | 一个资产版本对应一个不可复用的 ID，即 asset_id。不要再写一份别名 |
| entity_id | 对应 entities 的键，人物与声音共用 character_id，道具共用 prop_id。owner 从实体 name 推导 |
| asset_type | 细分类，映射至旧 kind 的表见 [TYPES](../tools/asset_library.py)。母图、设计图、俯视辅助、状态、纯后期均不可上传 |
| source_refs、parent_asset_ids、dependencies | 文字依据定位、实际图像父级、其他依赖。制表只许一个母图父级，dependencies 为空。面板同理，只认一个已批宫格 |
| visual_version、appearance_variant、age_stage | 媒体版、造型键、年龄阶段。声音身份版只在 voice_profiles 中维护。音频记录中的 visual_version 仅用作素材文件版号 |
| template_id、template_version、spec_sha256、look_sha256 | 制表任务自动给出，绑定布局、棚光与获批文字 |
| applicable_scope、approved_attributes、mutable_attributes | 可用 Clip ID 数组，空为全剧。获批职责数组和允许变化的状态。正式上传职责须在允许范围内 |
| file_path、sha256 | 以项目索引为基准的相对路径及文件摘要，register 可计算文件哈希。实际审图记录另绑定同一摘要 |
| approval_status、approval_refs | DESIGN、PROMPT、PENDING、REJECTED、APPROVED 或 RETIRED。只有 APPROVED 且有批准依据、实物和完整检查记录才可使用 |
| quality_report | 图像 IMAGE_REVIEW，声音和视频 MEDIA_REVIEW。填 reviewer、sha256、checks。制表另填实际观察到的 layout 与 studio。空景填 view_spaces 和 people_counts 各一项。生物填身体坐标 observed_markings |
| reference_role | 只在本段选择里给定。身份 identity、外观 appearance、衣物 costume、空间 space、光线 light、空间与光 space_light、可见面 visible_side、声音 voice、定格 frame、动作 motion |

[JSON Schema](../schemas/asset_index.schema.json) 可供编辑器校验基础结构。audit 另查文件、版本、审批与依赖，不能代替看图、听音或平台实传核验。无类型的裸图片映射只能预检文字，不能正式登记或导出。旧图须先核验来源、文件、上游、验收记录和用途，迁移为正式资产，再用 bind 重新绑定。1.0 模板已有冻结包保留原版，正式新任务按 1.1 版重新核验。不得只改版本号或替换哈希。

## 3　只绑定当前段实际上传的文件

```sh
python tools/visual_assets.py register project/index-01.json project/sheet.json project/index-02.json
python tools/visual_assets.py audit project/index-02.json
python tools/visual_assets.py bind project/index-02.json project/base.json project/request.json project/clip.json
python tools/visual_assets.py impact project/index-02.json HEAD-001-V1 project/clip.json
```

base 是本段原 DIRECT 清单，assets 为空，未绑定索引。新清单与它同目录，保留其他源路径。request 的 uploads 按实际上传顺序填写。单格可从 [request.json](../seedance-asset-designer/templates/request.json) 开始，须先登记所用面板。下例为批准整图时的结构，把示意值换成真实入口与核实依据。没有支持证据时改用验收过的面板，禁止用母图替代。

```json
{
  "entry": "实际入口及版本",
  "grid_support": {
    "character_grid": {
      "status": "SUPPORTED",
      "entry": "实际入口及版本",
      "evidence": "实际核验记录#段落或截图编号"
    }
  },
  "uploads": [
    {"id":"SHEET-001-V1","entity_id":"CHAR-001","reference":"@image1","reference_role":"identity"}
  ]
}
```

这里的 entry 是接收已制成素材的视频入口。整图须有相同入口、明确 SUPPORTED 和可定位的证据，生物整图用 animal_grid。人像和场景图用 @image1，音频用 @audio1，视频用 @video1，序号按媒体实际上传顺序填写。

程序按顺序写 upload_slot 和 mapping_status，确认的是本地映射，实际入口门禁仍需独立证据。只有选入 uploads 的资产占位。导演参考和后期图片不入列。图、声音样本各自指定职责，同一混音文件用原 voice_bindings 划分，音色及批准换声按[声音合同](../seedance-acting/references/voice.md)办理。

编译时原样引用 binding_line，例如「罗姨人物参考：@image1；面部身份」「罗姨人物参考：@image2；仅服装」。执行稿和送模稿保持同一顺序、姓名、标记和职责。不要另传图片路径、母图 ID、哈希或额外的图片输入字段。人物年龄从选定资产及其父级、角色 age_stages 或 age 继承，只提示与音色冲突，不改写获批声线。同角色同段不可混用两种年龄或造型。

bind 写出新的 manifest 与 .uploads.json 冻结映射。项目库存原始证据，asset_index 绑定本段映射文件与哈希。生成前、生成后和本地重导复核被选版本及上游文件。编译模型只收当段映射与职责。外审包保留版本和校验摘要，不拷入母图或项目库。离线外审修订仅用包内冻结证据，媒体另验。不要把项目库、制表记录或静帧制作词塞进 source_files。

## 4　交接和变更

按[批量交付](direct-delivery.md)登记并逐段运行。模型创作仍是 DIRECT 的独立上下文。check 核十五栏，model_prompt 核送模稿，G7 仍由外部审查。更换身份、母图、造型或媒体后，用 impact 传入相关集全部 manifest 定位受影响的段与 revision，只对这些段另建版本。不要改写冻结文件。audit 核查全库，grid 不检查无关剧集的事件。绑定时复核本 Clip 事件及对应实体的上一状态。跨集变化按 events 播序核对，变化用 change_ref，跨段跳变用 gap_ref。

### 实际绑定的核对范围

- `grid` 返回的 `checks` 与验收共用同一清单。B 版包含放大、锁骨以下裁切、无脸无颈、领缘至鞋底、侧边留白和鞋底线。附加要求写入记录的 `extra_checks` 后，再用 `checks` 取得全表。
- `upload_slot` 按全部文件的上传顺序递增。图片、音频和视频分别从 1 连续编号，例如 `@image1`、`@audio1`、`@image2`。人物、道具和场景共用图片序号。`@图1`、`@image1` 和 `<<<image_1>>>` 占用同一编号。填完清单后，正文沿用原标记。
- 同阶段的角色档案、母图、四宫格和面板如有冲突的视觉年龄，先回查原批准记录再绑定。视觉年龄与声音年龄不同时列入核听，保留批准声线。
- 锁稿对白按原文识别。带说话人或发声提示的台词可用中文引号、角引号或不加引号。素材路径、制作指令及对白以外的内容仍受母图隔离约束。

用 `events` 记录当前段真实状态。涉及造型时填写 `appearance_variant`，要指定该实体的上传文件时用 `asset_ids` 列全本段实际上传的 ID，不含仅供制表的父图。例如下列记录要求以工作装入画，衣袖在本段淋湿。

```json
{
  "entity_id": "CHAR-001", "clip_id": "E03-01",
  "in": "衣袖干燥", "out": "右袖淋湿", "change_ref": "script.md#L32",
  "appearance_variant": "work-v1", "asset_ids": ["SHEET-001-V1"]
}
```

入点与出点相同且恰为已批造型键时，程序也会核对该键。自然语言的状态仍由读稿者和审图者核实。绑定摘要包含所选实体的本段事件、上一段号及出点，后续无关剧集的事件不影响本段。更新这些依据或迁移带事件的旧绑定时，使用新清单重新 `bind`，已冻结历史包保持原样。
