# 同场串行接戏、字幕与原片交付

## 先分清两种字幕和两种抽帧

**下载原片中任何一处画内字幕，包括只闪一帧的对白、翻译、旁白字幕，或任何内嵌字幕轨（即使默认关闭），直接判不合格，必须人工审核。** 疑似文字、无法判定、未检查、解码不全均暂停。独立制作的外挂 SRT 单独保存。剧情需要的招牌、手机或信息卡按锁稿核对，不能确定是否对白字幕时转人工。

- 验收只允许在本地做检查用抽样、放大、标记和证据留存。抽样图、仍露头脸的接镜帧、拼图不得入资产库或上传。发现问题登记章集、段号、文件指纹、实际时间窗、画面区域、字幕内容或轨号、证据路径与影响到的下段。
- 发现字幕立即停止这条接戏链。禁止自动抽接镜候选帧、制作遮头图、引用既有帧、绑定、发出下段执行稿或生成。不得挑没有字幕的瞬间绕过，也不得自动裁切、抹字、去轨、转码、重生或替用户批准。已交的下游参考标失效，保留旧版和原件。其他独立场景可继续。
- 人工复核前保持隔离。确认有字幕的原片仍不合格，换无字幕来源后从下载校验重新开始。误报须有具名人工结论、时间、原片指纹和证据，在新目录重新验收。不得自动改判或删锁。中途发现漏检立刻更新该源的复核记录并重跑 audit，回查所有下游。技术通过、字幕抽查、表演接戏、资产批准、画布回读、生成授权分别登记。

## 分镜时整理字幕

由 Skill 维护资料，不让用户填表。每章或每集一个 group，clips 按实际播序。相对路径以任务 JSON 所在处为基准，清单沿用 DIRECT 的 clip_id、duration_s、dialogue。锁稿未编译时也可用同字段的分镜清单。每句保留 id、kind、speaker、screen_position、text 和可选的本段秒数 time。对白、心声、旁白、画外读声逐句核对，跨切整句只登一次。环境音、动作、角色名条与制作指令另列。无词段用空数组，累计时长照算。字幕只交外挂，画面保持干净。

```json
{"registry":"项目.sqlite","groups":[{"id":"E03","title":"第3集","clips":[
  {"manifest":"E03-01.planned.json","video":"原片/01.mp4",
   "binding":{"clip_id":"E03-01","revision":"R1","manifest_sha256":"清单指纹",
              "model_prompt_sha256":"送模稿指纹","assets_sha256":"上传素材指纹"}}
]}]}
```

示例只列本次已回的一段。文字阶段可省略 `registry`、`binding` 和 `video`。需要正式送模和回片验收的 DIRECT 清单登记前设 `"delivery": "model_prompt"`。提交时从批次候选的 `binding` 或单段结果的 `model_delivery.binding` 原样留档。回片时沿用该记录和登记时的清单，`registry` 指向同一项目登记库。缺记录、版本变化、文件变更或上游失效都需复核，不能用当前指纹补造旧提交记录。无版本的分镜清单只生成分镜质检结果，不能用于正式接镜或整集验收。完整流程见[两段同场示例](../examples/serial-flow/README.md)。

在 Skill 根目录运行。回片填真实文件，按可核实资料增填 expected_bytes、expected_sha256、expected_size（宽高数组）和 audio_required。无远端指纹只报字节数一致或本地留指纹。用 Python 3.11+ 执行 `python -m pip install -r requirements-media.txt`，另备 FFmpeg 与 ffprobe。

```text
python tools/episode_delivery.py plan 全集.json 分镜登记
python tools/episode_delivery.py scan 本次回片.json 质检01
python tools/episode_delivery.py audit 质检01 质检01/复核.json
```

- 一段下载即扫一段，本次清单只列已回片。检查非空、来源、尺寸、时长（默认容差 250 ms，可按实际容器用 tolerance_ms 指定）、音轨和字幕流，保留 scan.json。FFmpeg 严格全片解视频、逐轨解 PCM、OpenCV 顺读全部视频帧并核对帧数和时间。另用 ffprobe 核对首帧时间、末帧显示结束时间和画面总跨度，必要音轨也须覆盖容器时长。旧扫描缺少 `video_span_ms` 需重扫。三项检查可能共享解码后端。缺应有声音或有任何错误就隔离。无声设计写音频不适用。
- 本地逐张看抽样页，覆盖首尾、中间、约每秒和计划台词窗，检查全画面，特别是上下边、两侧和黑边。实听偏离时补看实际发声、切点和可疑区前后原分辨率连续帧。抽查结论只写“抽查 N 帧未见画内字幕”。无字幕轨不能代替看画面。
- 复制 review.template.json 为复核.json，保留源 SHA-256，逐片据实填 burned。NOT_REVIEWED 未验，NOT_SEEN 已看所抽画面未见字幕，SUSPECTED 疑似，FOUND 确认。异常证据写 notes。复核指纹不符时先找回对应版本，错误版本的人工判定不会隔离当前视频。实际检出的内嵌字幕轨始终拦截。发现即运行 audit，失败时保存人工复核记录，不能把状态改回 NOT_SEEN 自动解锁。字幕轨在 scan 即拦截。只有 SAMPLE_CHECKED 才继续验戏。
- 听原声并校 actual_ms，以发声 ID 对应本段起止毫秒整数数组。先核人、语气和声音，再核锁稿逐字、错读、漏句、多句、口型和跨段重复。差异记 notes，不擅改锁稿。无实听只交计划表。

## 字幕误报复核

字幕复核记录保存在登记库所在目录的 `.seedance-subtitles.sqlite`。无登记库的分镜质检使用任务 JSON 所在目录。保留数据库与原证据，同一目录下按视频 SHA-256 跨批次核对。旧版 scan/1 需重扫，历史疑似和确认项须按原证据登记并复核，不能当作已通过。

仅在人工确认画内字幕误报后，将实际结论保存为下列格式。时间须带时区，证据路径相对结论文件。运行 `python tools/episode_delivery.py resolve 质检01 结论.json`，指定最初触发待审的扫描目录。成功后另建目录重新扫描、抽查和验收。原记录继续隔离，内嵌字幕轨不能按误报解除。

```json
{"decision":"FALSE_POSITIVE","sha256":"原片指纹","reviewer":"复核人姓名",
 "reviewed_at":"2026-01-02T10:15:00+08:00","reason":"逐帧复查确认是店招",
 "evidence":"证据/复核记录.pdf","evidence_sha256":"证据文件指纹"}
```

## 多组并行、组内按实际回片串行

[分组](scene-continuity.md)后各组独立推进。一个组的等待或退回不影响其他独立组。每个组只保留一个在途段。经授权实际提交后，在该场景的 `*.handoffs.json` 的 `clips` 内为本段登记 `{"in_progress": true}`，收到原片后用真实回片记录替换。等待中不重复提交。分组仅用于制作调度，字幕和原片仍由章集清单按播序汇总。

`scene_groups` 中 `READY` 提示本组当前候选，`WAIT` 给出等待原因，`COMPLETE` 表示该组回片记录齐备并通过接戏检查。正式交付另按全集清单复核。未通过的接镜不能用预排稿提前开拍。

按[同场接戏](scene-continuity.md)一次排全场。首段使用获批空景或空间设计与角色、道具图。A → B → C 同场连戏时，先完成 A 的回片、字幕与接戏复核，再抽 A → B，确认并绑定后方可定稿 B。B 的新回片重复整套检查后才可抽 B → C。任何时候换上游版本都复核其后全部依赖。缺实片的下段只预排分镜、字幕与文字草稿，标题写清缺哪段实片。单段入口也核对前情。跨集未断戏照接，上集的场景表旁登记源片，下集的场景表旁登记接镜 links，抽帧命令传入下集场景表。只有[明确登记的独立转场](episode-production.md)才另起一条链，复用景不倒灌旧人物状态。

先把回片与分镜、锁稿和原空景逐镜对比。按 [Locations](../seedance-location-designer/references/higgsfield-locations.source.md) 定主地标、地面界线、机位、可走区域、实景灯开关和材质反射。按 [Prompt Writer](../seedance-prompt-compiler/references/seedance-prompt-writer.source.md) 分开记场内关系与本机位画面左右。核对每个人含背景人物站在哪侧、离台角几步、谁遮谁、身体朝向、重心、视线、本人哪只手握住哪里、道具归属和形态、实景光源、亮边、影子、曝光与白平衡。原片已有穿帮先列时码复查，不把错误当下一段事实锁死。关键落点看不清就暂停。

场景表 scene.json 的 clips 按播序写 clip_id。回片记录的 binding 与提交及扫描记录一致。旁置 scene.handoffs.json，示意如下。只在确实验收通过时记录 accepted。路径相对场景表，review 指向可回查的当前复核记录。抽帧前只需源片记录，links 验图后再填。B 回片后在 clips 增加 B 的同类记录及 used_frame_sha256，值取 B 实际绑定的 A → B PNG 指纹。按相同方法逐段追加。

```json
{"scene_sha256":"实际场景表指纹","clips":{
  "E03-01":{"video":"原片/01.mp4","sha256":"视频指纹","group":"E03",
  "scan":"质检01/scan.json","review":"质检01/复核.json","accepted":true,
  "binding":{"clip_id":"E03-01","revision":"R1","manifest_sha256":"清单指纹",
             "model_prompt_sha256":"送模稿指纹","assets_sha256":"上传素材指纹"}}
},"links":{"E03-02":{"frame":"接镜/A-B.json","sha256":"遮头PNG指纹","reviewed":true}}}
```

```text
python tools/seam_frame.py sheet 原片/01.mp4 本地检查/尾段.png --registry 项目.sqlite --scene scene.json --previous E03-01 --target E03-02
python tools/seam_frame.py mask 原片/01.mp4 接镜/A-B.png --registry 项目.sqlite --scene scene.json --previous E03-01 --target E03-02 --index 208 --people 2 --head 甲=178,226,65 --head 乙=385,276,53
python tools/seam_frame.py verify 原片/01.mp4 接镜/A-B.json --previous E03-01 --target E03-02
python tools/seam_gate.py scene.json E03-02 --registry 项目.sqlite --manifest E03-02.planned.json
```

1. 数值仅演示。先核源片验收记录再抽候选。选切点附近动作已落稳、接点没再变、人物和光向清晰的一帧。排除糊帧、黑帧、叠化和过渡。必要时扩大 --tail 秒数。时间来自真实显示帧序和 PTS，不能盲取末帧或拿更早的错误姿态。无可用帧则挂起。
2. Skill 看原图逐个标全所有可见头部，包括背头、半头、倒影、被挡的人和边缘群演。用原尺寸像素圆心 x,y 与半径，不要求用户量坐标。用实心中性灰圆 RGB(128,128,128) 覆盖头顶、五官、耳侧和下巴，尽量保住肩、手、鞋和物件。边缘允许圆心越界。遮不全或破坏关键接触就重选或重画。只输出无损 PNG 和来源 JSON。verify 逐像素核验，另放大看遮盖、站位和光影，程序不能判断漏掉的人。手部特写或空景确认全画面没有可见头部时，使用 `--people 0 --no-heads-confirmed-by 复核人姓名` 且不传 `--head`。仍须核图并验收来源。
3. 只给直接下一段追加经批准的 still 场景参考，唯一 approved_attributes 为 ["blocking_light"]，reference_role 同名。不得放进全场 shared_assets 或替代角色定妆、道具和空景。灰圆不进入成片。只按真实绑定顺序写图号，不当平台首帧、视频续拍或身份图。按原机位与新景别写出首镜能见事实，已完成的动作和对白不重演，手位变化须在镜内发生。镜头换侧不翻转真实光源。
4. seam_gate 在绑定前、写画布前和上游变更后复查。FIRST 只表示无需前段接镜的链首。WAIT、SCOPE_UNVERIFIED、READY_TO_BIND 均禁止当成已绑定。FRAME_BOUND 只证明本地证据匹配，仍须核实际节点、图片顺序和指纹。旧冻结文字不变，另建版本重新编译、验收。任何状态都不授权发起生成。

## 按章集交付

齐片后在新目录重扫规定播序的全集清单。每组对应一份已绑定的整集节拍表（`scope=episode`、`edit=whole_clips`），顺序和段数须完全一致，每集只列一次。逐段核对当前冻结版本、原片 SHA-256 和场景台账。末段和独立段同样需要 `accepted=true`，有接镜的段还须核对 `used_frame_sha256`。失败保留原件、证据和待审清单，未决项不得换目录绕开。

```text
python tools/episode_delivery.py scan 全集.json 全集校验
python tools/episode_delivery.py audit 全集校验 全集校验/复核.json
python tools/episode_delivery.py report 全集.json 全集校验 全集校验/复核.json
```

`交付/index.html` 按播序直接链接每段原片，单列分段及整章外挂 SRT。视频不复制、不打包。保留原片和页面的相对位置，跨盘原片保留原绝对路径。使用原片容器实长按毫秒累计，每章重置，分段 SRT 从本段零点计时。另有重剪时按最终时间线重新校时。回复按章集、原片段数与逐段链接、字幕链接列示，再列实测总时长、实际分辨率、来源比对、三项解码、字幕轨、画内抽查范围和按段号时码列出的重点复查项。不得照抄示例数字、把抽查说成整片无字幕或把技术通过当作接戏合格。
