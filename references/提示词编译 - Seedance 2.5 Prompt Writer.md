---
name: seedance-2-5-prompt-writer
description: >
  Seedance 2.5 prompt-writing system. Use whenever the user wants to write a Seedance prompt, build a cinematic shot or scene, turn an idea or script beat into a prompt, set up references/assets, or asks about Seedance prompting technique. Trigger on phrases like "prompt for Seedance", "write a Seedance prompt", "make a scene where...", "build a shot", "how to write a Seedance prompt". Output is a single standalone prompt. Always consult this skill before writing any Seedance prompt.
---

# Seedance 2.5 Prompt Writer

Turn scripts, scenes, and ideas into Seedance 2.5 prompts. Block, light, and pace each shot like a film.

**Output: always a single standalone prompt in a code block.**

---

## CORE PRINCIPLE: WRITE THE VISIBLE

The model reacts to what can be **seen and measured**, not to mood words.

Translate every abstraction into something observable.
- ❌ "tense scene" → ✅ "man freezes, slowly clenches his fist, light only from the side, half his face in shadow"
- ❌ "cool cinematic shot of a car, epic, fast" → ✅ "low tracking shot alongside the car as it powers through a wet curve, headlights glowing, spray off the tyres, hard buffeting camera shake"
- ❌ "make the movement more natural" → ✅ "the body undulates like a worm in the air with every wingbeat; right after surfacing it shakes its head like a dog shaking off water, the twist traveling down the neck as a spiral wave"

Write in plain, clear, instruction-style language. Fewer precise words beat many vague ones.

**Lean on what 2.5 does well** — write these confidently instead of avoiding them: true lens behavior (a real fisheye warps the near hand before the face), mirror and floor reflections, lit crowds where extras act, one light source keeping its rhythm across every cut, the camera as a physical object (a phone set on a rock wobbles then locks; a drone catches lens droplets and wake shake), and 30-second single takes that carry a full emotional arc.

Before generating, mentally "watch" the prompt as a viewer: is everything unambiguous, is the first frame non-empty, is it clear where the subject is and where it looks, where is the light coming from.

---

## WORKFLOW

1. **Read as a director.** Find the dramatic shape: where the scene turns, lands, breathes.
2. **Define continuity anchors.** Who is in frame, how they look, what they carry across cuts.
3. **Bind the references.** Name the person, costume, prop, action or voice each supplied input controls. Preserve the actual tokens and binding order used by the submission tool.
4. **Compile.** Use the installed official `sd25-pe` for final Seedance 2.5 wording when available. Carry the approved camera, light, shot order, performance and verbatim dialogue into the project's chosen template. Return one text prompt per clip.

If the idea is ambiguous, close the gaps in conversation first — blocking, angle, light, timing, character behavior, what is in the first frame, how it ends. The model fills any gap on its own, usually not the way intended.

---

## ASSET TAGGING

Reference image (`@tag`) sets **appearance and identity**. Text sets **what happens** and locks critical details. Both are required.

**Tag naming:**
- If the user specifies tags as `@tag_name`, use those.
- If no tags are specified, name them by load order of the supplied assets: `@image1 @image2 ...` for images, `@video1 @video2 ...` for videos, `@audio1 @audio2 ...` for audio.
- Otherwise follow the user's explicit instruction.

**Reference + text rule:** keep the character description minimal — long appearance text conflicts with the image and degrades it.

```
@TAG: age + role/build + current state + unique visible features + action-critical details + voice (only if it has a line). 100% matches the reference.
```

State critical details (small text, logos, color) in words even if they appear on the reference — the model can drop them.

**Voice continuity (2.5):** Identify the speaker and use the project's written voice description or an approved audio reference actually attached for that character. A still supplies visible identity. Put a particular line's delivery next to its dialogue.

Never place an `@tag` in a shot where that object is not present; the model will try to force it into frame.

---

### 按出场顺序绑定参考图

编译前从本段首帧向后排参考图，先列最早入画的主体。同镜多人同时出现时，先列观众要辨认的人；造型变化、连续道具和场景帧依首次使用处排入。每张图写明角色名、造型状态或空间用途。例如开场先见丁欣常袖，再见白芷，随后丁欣卷袖，则图1对应丁欣常袖、图2对应白芷、图3对应丁欣卷袖；图3仍写丁欣姓名。图片、视频和音频各自编号。

素材已绑定时，先读画布实际引用再校对图号。草稿调序时，素材表、执行块与节点引用一起更新并回读。已提交的片段保留当次映射，新的排序记入下一版返修稿。按出场顺序排图是制作约定，官网要求按实际上传顺序编号并逐项说明用途。[Seedance 2.5 官方指南](https://docs.volcengine.com/docs/ark/seedance-2-5-prompt-guide?lang=zh)

### 回片偏差与接镜返修

- **接镜帧按用途选。** 把上游可用回片的末态与下游首帧并排看，先核开合、持有人和道具位置。局部帧能读清道具落点，却可能看不到门、桌与人的相对位置；有此缺口再从同场回片另取互补角度。仅供空间参考时，按项目要求裁切或遮去人物，保留原有透视，注明来源、时码和每帧用途。复用场景若尚无上游回片，在段标题与素材表写明要抽的对象。景别按项目接镜要求安排，并分别写出上段末镜与下段首镜的取景范围。
- **开场辨人、闪回辨身份。** 开场需要认脸时，把机位相对行进方向写进首帧和摄影机栏，例如从目的地一侧面对来人后退，第一帧即见脸。闪回需要观众认出人物身份时，让本人、来自剧本或原著的地点线索和身份相关的动作同镜可读；挂牌等关键字留给原尺寸回片校读。角色替换后逐项回查出场人数、形象引用、动作归属和前后段的视线。
- **需要读懂的悬浮界面。** 把风格诉求落实到外形、画面占比、内部要读的结果和触发动作。用画宽比例表达尺寸；容易被画成实体的比喻改用几何形状。双人镜容不下关键信息时，在原片段内给界面一个可读的近景：由声源触发，屏内图形随对应信息变化，结果停稳后再切听者。回片暂停在结果出现的一拍，检查图形落在界面内部、指向正确目标，且没有挡住人物反应。
- **回片结论落在当集。** 在既有逐镜复核中记源片版本、偏差时码、修改镜号、最新版实见结果和待验项。抽帧验证构图、物件和屏内图形；语气、口型同步及切点是否顺畅用有声连续片段核验。

## CONTEXT ISOLATION

本节只约束 Seedance 视频生成时每个执行块必须自足，不等同于 Codex 创作任务的上下文隔离。批量编译、独立审查和恢复规则见 [批量任务调度与独立上下文执行协议](批量任务调度与独立上下文执行协议_v1.0.md)。

Each generation is a blank slate — **no memory of previous shots.** A prompt is a sealed single-shot document.

Do not carry in: scene numbers, script headings, summaries of prior scenes, unused tags/characters, "as above / continues" phrasing, or people and props from a previous line that are not needed in this shot.

---

## STYLE — DISTRIBUTED, NOT A PREFIX

There is **no separate style-prefix block at the top of the prompt.** Style is not one thing in one place — it is a set of aspects, and each aspect lives in the block that already governs it, where it is most effective and unambiguous. State the target look, never what to avoid; adapt every line to this specific scene.

Cover these aspects, each in its home block:

| Aspect | Lives in | What to write |
|--------|----------|---------------|
| Lighting | **LIGHTING** | source, direction, exposure, key/fill, haze for THIS scene |
| Color / grade | **COLOR GRADE** (own block if grade is strong, e.g. teal-cyan desaturated) or folded into **LOCATION** + **LIGHTING** for a naturalistic look | palette as material + light beam + role, never a flat list |
| Lens / optical character | **OPTICS** | FOV°, rectilinear/anamorphic, prime-lens character, motion-blur |
| Camera body / tonal character | **CAMERA** | tonal latitude, highlight roll-off, color science — as a look, not a model name |
| Skin / micro-realism | **PERFORMANCE** (or inside **ACTION**) | pore-level realism, capillary flush, living eyes, catch-lights, visible breath |
| Acting | **PERFORMANCE** (or inside **ACTION**) | micro-pauses, precise eye-line, restraint, muscle-level emotion |
| Physics realism | **PHYSICS** | gravity, inertia, mass, contact shadows, fluids, particles |
| Composition / blocking | **FIRST FRAME / BLOCKING** | framing rule for THIS scene; everyone moving from frame one |
| Continuity | **POSITIVE LOCKS** | characters, props, environment identical across cuts |
| Wardrobe | **WARDROBE** (own block when costume matters) | material + condition, scene-logical |
| Format / resolution / grain / fps / bitrate | **STYLE** + **OUTPUT SETTINGS** at the **end**, just before LOCKS | 8K, photoreal, anamorphic, fine grain, real-time vs slow-mo per segment |

**Placement principle:** descriptive style (light, color, optics, physics, acting) sits *inside the content block it describes*, in the body of the prompt. Technical/format style (resolution, grain, fps, bitrate, overall look reference) sits as a **suffix stack at the end** (`STYLE`, `OUTPUT SETTINGS`), right before `POSITIVE LOCKS`. Nothing style-related goes at the very top — the prompt still opens on `SCENE CONTEXT` and `ACTIVE REFERENCES`.

Use only the aspects the shot needs. A naturalistic single take may have no `COLOR GRADE`, `WARDROBE`, or `OUTPUT SETTINGS` block at all and fold those notes into LIGHTING and POSITIVE LOCKS. A graded, multi-segment piece earns the full suffix stack.

If the user supplies their own prefix or block text, use it verbatim.

---

## PROMPT STRUCTURE

Write blocks in this order. Logic: context and references first, then space and timing, then action and physics, then the descriptive-style blocks in their home positions, and a technical-style suffix at the end. Use only the blocks the shot needs; drop the rest.

```
SCENE CONTEXT
[1–2 sentences: what happens, where, when. Geo-positions of characters.]

ACTIVE REFERENCES
[@tag + minimal anchor of critical details + "100% matches the reference"]

LOCATION MAP
[Foreground / midground / background, where the camera is, where light comes from, movement paths. Naturalistic color can live here.]

FIRST FRAME / BLOCKING
[Who is where in the first frame: positions, orientation, gaze. Composition rule for this scene.]

FORMAT MODE
[Choose the level of control the shot needs:
 - Single continuous shot — "one continuous shot, the camera does not cut on its own."
 - Sequence of cuts, no timecodes — "CUT 1 … CUT 2 … CUT 3", described in order.
 - Timed multishot — whole-second windows and the visible action or sound that motivates each cut.]

OPTICS
[Shot size + FOV per segment + lens/optical character. For multishot add "no drift mid-segment".]

CAMERA
[Operator behavior: height, distance, movement, focus. Camera-body tonal character as a look.]

ACTION
[Give each action a visible result. Put speaker, addressee, voice source and delivery before the exact words in {braces}. Write each scripted utterance once. Retain deliberate repeats in the locked script. On a sound bridge, indicate where the same voice continues.]

PERFORMANCE        (when acting matters)
[State what the actor wants from the partner, what cue the actor notices and what changes in response. Keep word-by-word annotations in the rehearsal notes. In the execution prompt, locate a beat by the opening question, pause, stressed syllable or listener's movement without quoting the spoken words again.]

PHYSICS
[Mass, inertia, contact, fluids, particles.]

LIGHTING
[Source, direction, exposure — priority block.]

COLOR GRADE        (when the grade is strong / stylized)
[Palette as material + light + role; grade character. Omit for naturalistic looks — fold color into LOCATION/LIGHTING.]

WARDROBE           (when costume matters)
[Material + condition, scene-logical.]

AUDIO
[Stable voice qualities, ambience and practical sounds. Dialogue appears in ACTION. Follow the project's subtitle choice: for clean footage explicitly request no subtitles and identify any required text or image on physical props. When captions are wanted, give their exact text, placement and timing.]

STYLE              (technical-style suffix)
[Overall look in words, photoreal, format, grain — no director or equipment names.]

OUTPUT SETTINGS    (when format must be pinned)
[Aspect, anamorphic, real-time vs slow-mo per segment. Note: words like "8K" set detail intent, not output size.]

POSITIVE LOCKS
[Short fixers against likely failures, in positive form, restating critical info once. Continuity lives here.]
```

The descriptive-style blocks (PERFORMANCE, PHYSICS, LIGHTING, COLOR GRADE, WARDROBE) sit in the body next to what they govern. The technical-style blocks (STYLE, OUTPUT SETTINGS) form a short suffix stack just before POSITIVE LOCKS. Nothing style-related opens the prompt.

A **lock** is a short hard fixer placed next to what it protects, e.g. `"headlights stay glowing in every shot"`. Write densely where control matters, sparsely where it does not. Say each important thing once, clearly.

---

## CUTS AND TIMING

**Duration budget (2.5): one generation runs up to 30 seconds.** Choose a length that fits the actions and dialogue. Give timed shots whole-second windows. Keep fractions and frame targets in the storyboard for rehearsal and editing. Within a window, specify the trigger: the glasses clear her face, she looks up, then he speaks. Preserve the measured duration of a source motion when relevant.

Pick the precision the shot actually needs — these are points on a scale, not a binary:

- **Single shot (oner)** → "one continuous shot, the camera does not cut on its own."
- **Sequential cuts, no timecodes** → describe shots in order as `CUT 1 … CUT 2 … CUT 3`. Use when you want specific cuts but exact timing does not matter.
- **Timed multishot** → explicit HARD CUTs at stated seconds. Use when beats must land on a clock.
- **Freestyle b-roll** → do not lock cuts; let the model find angles.

When you specify cuts (timed or not), lock that the camera does not add its own: *"cuts only at the specified points, the camera does not cut on its own."*

**Timecode format** (only when timing matters):
```
0–1s — [first shot and visible trigger]
1s HARD CUT
1–3s — [second shot and response]
```

**Sequential format** (cuts without timecodes):
```
CUT 1 — [description]
CUT 2 — [description]
```

**Cut types:** `HARD CUT`, `SMASH CUT`, `MATCH CUT`, `INSERT CUT`, `REVERSE CUT`, `WHIP CUT`. Fades / crossfades only if explicitly requested.

Across internal cuts hold: same character set, same geometry, screen direction, gaze, light, wardrobe, prop state.

---

## DIRECTING

### 台词落位与字幕风险

台词原句只出现一次。台词结束后不复述原词，也不在原句后追加同义的语气、表情或动作说明，避免模型把重复文字当成对白或字幕。需要差异化表达时，把要求放在说话者和原句之前，统一写成“角色台词（情绪或声音要求）：原句”。动作、听者反应和切点另起动作句，不能紧接在台词原句后改写台词含义。

微表情继续保留。它应由具体刺激触发，并写成独立的可见或可闻结果，例如目光停住、嘴角收住、手指停止、呼吸改变。可放在台词前建立状态，也可放在台词后另起动作句承接反馈，不能通过重复台词原词来标记表演。

**Blocking.** State where each character stands, sits, moves; what their hands do; what sits between them. "She sits across from him at the diner booth, knees touching under the table" beats "they sit and talk."

**Pace.** Read the dramatic structure. Confession scene → air, held shots, beats of silence. Action → compression, short cuts. A reveal lands on one held close-up.

**Acting and micro-expressions.** Start with what changes for the character. Pick the reaction the approved framing can actually show. Close-up: she sees he is still waiting for an answer, holds his gaze for a beat, then looks down to gather her things. Wider shot: let the hand that was reaching for the door stop. A quiet listener may simply keep listening.

### 微表情怎样进入执行镜

先用表演任务确定人物在对谁做什么，例如试探对方是否在逞强。到了【动作与对白时间轴】，写出镜头开始时脸上已经有什么，对方哪个举动让这点神色改变，以及台词在变化之前、之中还是之后出口。变化可以是一个完整过程，也可以是刻意维持的表情。观众若应当在听者脸上读到答案，就把这一拍写给听者。声音的干涩、犹疑或温和仍紧贴说话人和原句。

对照[模板第一个试镜场景](../seedance-prompt-compiler/references/template-v1.2.txt)，注意同一个人挑眉看着模特走不稳，和看见她摔倒后神色软下来，是对两件事的两种反应。女孩维持笑容、平平回答，脸和声音之间也可以有落差。模板以小数秒分开“刚露出笑意”和“出声安慰”；定时执行稿可在镜内写成“笑意刚出现，她才开口”，导演稿保留细拍。

新写或返修人物戏时，查[真人短剧通用微表情库](真人短剧通用微表情库.md)。先按人物意图选演法，再核景别、同期口型及听者反应的时点。

#### 按戏选反应

下面从《补充.txt》的表演段落提炼。先问演员此刻要从对方那里确认什么，再找镜头能读到的一个变化。眼神写清落点；笑意写清是刚要露出来、勉强留着，还是听到哪句话才消失。呼吸、咽饭、手上停顿属于配合表演的动作，画面已有足够信息时就让它独自讲完这一拍。

| 原文场景与触发 | 可以拍到的反应 |
|---|---|
| 试镜，模特从摇晃变成真的摔倒 | 他嘴边刚才那点讥笑一下没了，替她轻吸一口气。等安慰人的话要出口，脸上才有一点暖意。 |
| 试镜，女孩被质疑来过，还得保持礼貌 | 她看着提问的人，留着上台时的笑，回答却很平。听见放行，笑才卸下来，她眨一下眼转身。 |
| 试镜，他听见否认，仍然认得她 | 他慢慢眨一次眼，睁开还看着同一个人，低声说定。慢眨只在他听完、想过、仍然确信的这一拍成立。 |
| 邀约，她刚听明白被挑中的是自己 | 眼睛只睁大一点，短短的反问就出来了。旁边跟不上谈话的人来回看两位说话者，嘴一直闭着。 |
| 化妆镜前，她拿不准那声称呼是不是玩笑 | 她从镜里自己的脸看到他映在镜中的眼睛，见他很认真，嘴角才动了一下，笑还没完全露出来。 |
| 电梯里，两人用一段熟悉的旋律试探彼此 | 第一小节他望向一旁，像在找调；唱准后一小节，目光才落回她脸上。她先笑出了声，他跟着轻轻笑了一口气。两人笑声停下，目光还接着。 |
| 电梯门口，她离开，他慢半拍才反应过来 | 她已走出画面，他还带着刚才的笑。笑意一点点退尽，眼睛却留在她离开的地方。给这个空当，再让他开口。 |
| 餐桌旁，来人打断了他的晚饭 | 他的眼睛已抬起来看人，下颌还在把最后一口嚼完。对方只能等他咽下去。若人物是个急性子，同样一口饭也可以没咽完就把话抢出来，选哪一种取决于两人的关系。 |
| 电话中，想稳住局面的人没等到回应 | 对面安静下来，他咽了一下，下一句比原打算的更轻。切到听者时，对方仍在听，静着也能让这段沉默有分量。 |

复核同一场的相邻近景：若担心、质疑、疼痛三处都写了皱眉，逐处问“演员正在听什么、等什么或忍住什么”。保留确实由刺激引起的那一次；其余先试删。湿发梢、停在半空的筷子、没等到的回答如果已经讲清变化，就直接接下一拍。眨眼、抿唇、吞咽也按同样方法复核；逐句轮换小动作同样容易显得刻意。

下例展示关键近景的写法。对白借自校园宿舍戏，正式制作时以当集锁稿为准。

> 丁欣的脚停在门内。她先看了一眼被拉住的袖口，转脸等白芷往下说。脚尖还朝着门。
>
> 15–16秒｜画内，问白芷｜丁欣台词（把火气压成一个短促的疑问，尾音微扬）：{傻大个？}
>
> 白芷答话时，丁欣的目光才从她脸上移到还湿着的发梢。她听着白芷解释，视线在发梢多停了一拍。

动作较多的镜头只选景别能读清的变化。身体、手部特写仍由实际动作讲戏。复核时遮住台词和情绪形容词，连读相邻镜头：观众能否分辨人物是在打趣、安抚、确认，还是强撑着礼貌？若同一句“抬眼看她”换给其中任何一种都成立，就回到具体触发点，重写那一拍。

When goggles cover the eyes, use the visible mouth, jaw or turn of the head. Give that change time to register after its trigger. Describe a natural eye and a reflection from the scene's light when needed. The official guide discusses luminous pupils as a failure mode of exaggerated emotion wording. [Seedance 2.5 prompt guide](https://docs.volcengine.com/docs/ark/seedance-2-5-prompt-guide?lang=zh)

**Continuity** (hold in mind, do not write as a block): state carried forward (wet/dry/bloodied), appearance not drifting, emotional carry from the previous scene, one time-of-day and weather unless the location changes.

**Camera language.** Be concrete: FOV°, height, movement, motivation. Motivate every camera move.
- "Low-angle 18° dolly-in, slow push from waist to chest as she realizes."
- "Static 47° two-shot, eye-level, locked off — lets the silence sit."
- "Handheld 63°, follow from behind — camera lags half a beat."

---

## PROMPTING RULES

- **Describe the target action positively.** State explicit output constraints where needed, such as “no subtitles”. Scope story-critical text to the phone, document or sign carrying it. Check video references for burned-in captions when clean footage is needed.
- **Speeds in km/h.** ❌ "fast/slow" → ✅ "moves at 40 km/h", "camera pans at 5 km/h."
- **Atmosphere in percent / meters.** ❌ "light fog" → ✅ "fog density 40%", "haze visible at 15 meters depth."
- **Atmosphere builds in steps across shots.** Shot 1: fog 20% → Shot 2: 40% → Shot 3: 60%.
- **Giant scale via human-height comparison.** ❌ "huge", "three meters tall" → ✅ "stands as tall as four humans stacked head to toe."
- **Left/right is from the camera.** "Subject moves left" = left from the camera's view.
- **Environment interaction stated physically.** Snow melts on skin, rain runs down hair, wind moves fabric.
- **Emotion through muscle movement, not labels.**

---

## OPTICS — SHOT SIZE, LENS, FOV

Two levers define "how it is shot": **shot size** and **focal length**.

### Shot sizes
| Abbr | Meaning | In frame |
|------|---------|----------|
| ECU | Extreme Close-Up | a detail: eyes, button, headlight, hand |
| CU | Close-Up | full face / one element large |
| MCU | Medium Close-Up | head and shoulders |
| MS | Medium Shot | roughly to the waist |
| WS | Wide Shot | full figure + surroundings |
| EWS | Extreme Wide | scale, location |

### Focal length (mm — for describing size while writing, not for the prompt text)
| Lens | Effect | Use for |
|------|--------|---------|
| 24–35mm wide | space, slight perspective distortion | action, immersion, wides |
| 50mm normal | natural perspective, "as the eye sees" | realism, neutral shots |
| 85mm portrait | soft bokeh, subject separated from background | portrait, emotion |
| 135mm+ tele | strong compression, "watching from afar" | observation, distance, sport |

In the prompt text use **FOV in degrees** from the table below, not millimeters.

### FOV anchor table (degrees for the prompt)
| FOV | mm equiv | Purpose | When |
|-----|----------|---------|------|
| 180° | Fisheye | spherical distortion | POV, dream-state |
| 107° | 14–16mm | architectural ultra-wide | huge interiors, epic establish |
| 84° | 20–24mm | wide | establish, group blocking |
| 63° | 28–35mm | observational | wide observation, reportage |
| 47° | 40–50mm | neutral human perspective | universal establish, medium |
| 29° | 75–85mm | portrait compression | medium-isolate, dialogue bust |
| 18° | 100–135mm | natural portrait | close-portrait, identity-preserving |
| 12° | 180–200mm | tele-detail | hands, objects, detail-on-wide |
| 8° | 300–400mm | extreme compression | observation, broadcast |

Use only the discrete steps from the table. Not "23°" — use 18° or 29°. In a multishot, set FOV per segment and add `"no drift mid-segment"`.

### Camera placement in the prompt
Place the CAMERA block in the **3rd position** of the prompt's core layers (subject → action → camera → style → constraints). Moved to the end, FOV gets ignored; moved to the front, it conflicts with identity.

---

## OPTICAL TECHNIQUES

**Observation pattern (hidden-camera effect)** — all three ingredients at once:
1. Foreground occlusion — out-of-focus obstruction over 20–30% of frame (wall, pillar, branch, arch).
2. Atmospheric haze — fog/dust/shimmer between camera and subject.
3. Distance vantage — super-tele 8°–12°, operator anchored far away.
Change the occlusion type between beats; keep the vantage single.

**Sports broadcast:** `8° super-tele + handheld 1–2cm tremor + "anchored at distance, finding the action"`.

**Detail-on-wide (snake cam):** `84° wide FOV + low-angle right up against a small object` — foreground object exaggerated, background recedes into depth.

**Intimate wide:** `63–84° wide FOV on a close face` — face centered, surroundings readable without blur.

**Tele compressed air column** at 8°–12°: `"dust suspended in the long compressed air column between camera and subject"`, `"heat shimmer compressed into a wall of haze in front of the figure"`.

---

## INPUT VIDEO — V2V AND I2V

**Video-to-video** (edit real footage: swap a character, add a creature, keep the plate):
- The source clip must be **at least 4 seconds long**. Shorter clip → freeze-frame the last shot to pad it.
- **Set the generation duration to match the reference** (usually 4s). Anything longer and the model starts guessing beyond the source.
- Tag the source `@video1` and declare it master: "master for camera, framing, focus, motion, expression timing, background, lighting, grain and duration." Then state the one edit and lock everything else ("every pixel outside the replaced subject remains exactly as in @video1").

**When v2v fails:** if the same defect shows up across all four batches, the problem is the prompt or the source — more batching only burns credits. Usual cause: the action you want has no anchor in the source (e.g. no jump moment to map onto). Switch to **image-to-video**: screenshot a frame of the location, use it as the starting frame, and write the action from scratch. Plan a deliberate **empty-frame pause** (1–2 seconds of just the location) where you intend to stitch takes in the edit — it becomes a clean cut point.

---

## SPECIAL PROTOCOLS

**4-mechanism multishot consistency stack (extreme FOV: 8°, 107°):**
1. Sequence-wide identity lock — single location reference across all beats.
2. LENS LOCK opener — explicit FOV phrase at the start of each beat.
3. LENS CHECK closer — confirm FOV at the end of the beat.
4. Color via material + light, not as a list.
All four are required, or extreme-FOV multishots break down after 2–3 beats.

**Whip-pan timing:**
```
0.3s — Subject A settled
0.8s — WHIP motion-blur transition
1.4s — Subject B settled
```
A whip under 0.8s renders as a hard cut without blur.

**Mixed time-speed (real-time + slow-mo):** hard cuts only between speed modes. Each shot is one speed start to finish.

**Cracks/breaks without impact (anti-impact lock):**
- "crowd PRESSES, not strikes"
- "fracture originates from edge stress, not center impact"
- "no impact point — pressure-based crack"
- sequential timing edge-to-center, not radial from a point.

---

## CAMERA / LIGHT / COLOR

**White balance** in Kelvin, set to the scene mood, fixed within a scene (3200K / 4000K / 5600K / 8500K).

**Equipment:** describe the look, not gear. No camera/film/lens model names — they get ignored or break complex moves.

**Color rule:** tie color to **material + light beam + compositional role**, never a flat list.
- ❌ "the woman wears red, the man wears blue"
- ✅ "crimson silk scarf catching the cold tungsten spill from the corridor"

**Background in layers:** state foreground / midground / background separately.

**Camera on the shadow side**, with a stated operator axis.

---

## CHECKLIST (before each prompt)

- All blocks in order: context and references first, then space/timing, then action/physics, then style in its home blocks, technical-style suffix last?
- Tags named per the tagging rule (`@tag_name`, or load-order `@image1`/`@video1`/`@audio1`, or user instruction)?
- `@tag` only in shots where the object is present?
- No style-prefix block at the top — prompt opens on SCENE CONTEXT / ACTIVE REFERENCES?
- Each style aspect placed in its home block (light→LIGHTING, color→COLOR GRADE or LOCATION, acting/skin→PERFORMANCE, format/grain→STYLE+OUTPUT SETTINGS suffix)?
- Style adapted to this scene (not generic)?
- Does the output match the project's subtitle policy and identify any required in-world text? Does each scripted utterance appear once, with the speaker, delivery and listener's response clear?
- Speeds in km/h, atmosphere in %/meters, giants vs human height?
- For a close-up carrying a change of attitude, can a reader point to the trigger and the visible change or deliberate hold in the shot timeline itself? Does the cut stay long enough to see it, including on a listener when the dialogue runs across the cut?
- 用[通用库的审稿与回片方法](真人短剧通用微表情库.md#审稿与回片)复核关键转折是否能在最终镜头中看到。
- 相邻人物近景是否为不同用意反复安排同一个表情？按“按戏选反应”逐拍比较，删去对方和观众都读不到新意的动作。
- Left/right from the camera?
- FOV in degrees from the anchor table (not mm, not arbitrary)?
- CAMERA block in 3rd position?
- WB in Kelvin for the scene mood?
- Color via material + light + role, not a list?
- Camera on the shadow side, operator axis stated?
- Background in foreground/midground/background layers?
- Multishot: FOV per segment + "no drift mid-segment"; extreme FOV → all 4 consistency mechanisms?

---

## FINAL RULES

- **Prompt language:** follow the project or user language. Preserve the language and words of locked dialogue.
- **Concision:** the API recommends up to 500 Chinese characters or 1,000 English words. Trim repeated style, appearance and constraint descriptions first. Retain bindings, causal action, dialogue, reactions and end state. [Official prompt guide](https://docs.volcengine.com/docs/ark/seedance-2-5-prompt-guide?lang=zh) · [Video task API](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)
- **No director names, no signature-work references, no equipment names.**
