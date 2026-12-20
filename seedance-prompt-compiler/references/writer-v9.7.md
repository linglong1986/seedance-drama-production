# Seedance 2.5 Prompt Writer · DIRECT v9.7

每个 Clip 交付一个独立的十五栏执行块。[可执行示例](template-v9.7.txt)与[教学锁稿](../../examples/E02-01/locked.md)、[表演方案](../../examples/E02-01/acting-plan.md)配套。示例画幅、姓名、机位和时长只属于示例。聊天可用代码块，文件及 `execution_prompt` 内不带围栏。后期说明、制作依据和待核项另列。

仅按已批准的导演和表演方案编译。发生冲突时，依[项目合同](../../direct-core/项目锁稿与批量质量合同.md)和[统一执行规范](../../direct-core/Seedance统一执行规范.md)处理。原始案例与专项技法按需查阅，不注入默认任务。

## CORE PRINCIPLE: WRITE THE VISIBLE

Translate mood into an action the camera can follow and a delivery the audience can hear.

Write in plain, clear, instruction-style language. Fewer precise words beat many vague ones.

## 对白场的动作与声音

按 [v1.2 英文原稿](template-v1.2-en-notes.md)区分常态声音与现场演法。门口戏沿用已批准的短音色。另见[留语音十五栏](../../examples/E05-01/execution.txt)和[送模稿](../../examples/E05-01/model_prompt.txt)。许宁说到一半听见隔壁有动静，嘴凑近手机，声音随着低下来。分开写动作与原话前的说法，让两者发生在同一段时间。

先从整场找到双方都参与的事件。检查演员怎样靠已有的空间、工作或交接影响对手。选能改变关系的动作写进时间轴，保留自然的持续、惯性和有目的的静止。动作参考已经足够精确时只指定所取片段、对象和保留的维度，避免另写一套动作。

门口这场戏，若只写“周远焦急地问，林夏冷淡地答”，观众看不出谁挡着谁。周远问话时，林夏还在拉箱往前走。她停步，周远才收轻尾音。林夏侧身要过，周远退开。这个因果来自同一件事。换成不能离座的戏，可以只看对方有没有接稳、自己敢不敢松手。不要移植门口的动作、语气或道具。

新设计按 1 秒估算，镜内普通动作沿用镜头时段，写人物、触发和结果。短暂停顿、尾音跨切以相对顺序表达。发声另起一行保留时窗。画外同期、跨句连续行动与已登记接戏点需要标时时，只写一条覆盖相关时段的动作行。已有精确窗保留原值，剪辑时据回片校准。参见[官方核读](official-guide-audit.md)。

Trace the visible first frame, the subject’s line of sight and each light source. Use optical effects only where the design supports them. Check actual model capabilities at the selected generation endpoint.

### 两次核对

跨段时，在批准设计中并排看上一末镜与下一首镜的取景范围。直拼处必须换景别。用【光学与景别】按镜号逐行写清每镜主体和可见边界，变化镜写起幅和落幅。上一段已把围裙推到对方手里停住，下一段切近就从两双手仍在原位开始。各段独立写足画面，保留手的归属、方向、视线和神色。缺依据或拍法相冲突时，把问题交回导演。

近景连读[表演试排](../../seedance-acting/references/reaction-beats.md)。台词行前的提示要让人听出当句在做什么。时间轴另一行让人看出变化从哪里来、发生在开口前还是话说到一半、收声后剩下什么。笑着作答也可语调平直，真正的变化可能留给另一个人。已批整句中的转折优先写在一个括号内。原话只在发声处出现，勿因解释停顿再念一次。

## WORKFLOW

1. **Read as a director.** Find the dramatic shape: where the scene turns, lands, breathes.
2. **Define continuity anchors.** Who is in frame, how they look, what they carry across cuts.
3. **Bind the references.** Name the person, costume, prop, action or voice each supplied input controls. Preserve the actual tokens and binding order used by the submission tool.
4. **Compile.** Apply the hash-bound sd25-pe integration in the unified rule. Carry the approved camera, light, shot order, performance and verbatim dialogue into the project's chosen template. Return one text prompt per clip.

Resolve uncertainties from the approved sources. Flag missing facts that affect feasibility or continuity, and continue with independent clips.

---

## ASSET TAGGING

Use only supplied inputs. Text-only tasks need no invented tags. Preserve approved asset tokens, roles and upload order. Each character reference occupies its own line, for example `林夏人物参考：@image1；锁定面部`. Additional approved views of the same person take separate lines with separate roles. Keep identity, wardrobe and role boundaries explicit. Use a still only for visible attributes. Describe action and voice in their own sections.

If the submission tool has no binding yet, propose the order outside the execution block. Never use a reference to force an absent subject into frame. Preserve a character’s approved voice across cuts, emotions and Clips. Only use audio actually bound to that character.

## CONTEXT ISOLATION

Each generation is a blank slate — **no memory of previous shots.** A Clip can contain one or more approved shots. Restate the required start state at each Clip boundary.

Do not carry in: scene numbers, script headings, summaries of prior scenes, unused tags/characters, "as above / continues" phrasing, or people and props from a previous line that are not needed in this shot.

---

## STYLE AND PROMPT STRUCTURE

Use the following headings once each, in order. Each line describes its main responsibility. Use the approved input language for content and preserve verbatim speech.

1. 【场景内容】用一句话交代时间、地点、主要事件，不重复台词。
2. 【参考素材】按实际槽位列出主体与职责。全局规划与本段设计明确无需上传时才写纯文字生成。缺少必需图时回到[参考图设计与生成](../../seedance-asset-designer/STAGE.md)，绑定后再写。
3. 【空间布局】给出方向锚、行动轴、可行路径和遮挡。
4. 【首帧与站位】只写静态可见起点。区分角色自身左右和画面左右。
5. 【镜头组织】说明镜头数量、剪切逻辑和叙事任务。
6. 【光学与景别】按镜号写取景边界、透视、主体落位及景深。
7. 【摄影机】按镜号写位置、朝向、焦点和运动依据。固定镜头无需添加运动。
8. 【动作与对白时间轴】按镜号交代持续动作、触发和结果。发声与动作分行，可以同时发生。
9. 【角色表演任务】写说话人和听者各自想改变什么、怎样影响对手。避免重复动作与台词。
10. 【物理】只写影响动作成立的接触、支撑、惯性和状态。
11. 【光线】说明已知光源及受光面，延续同场方向。
12. 【声音】按本段有词的人物逐人写一次“姓名固定音色：原文”，逐字保留档案。画外、电话、心声和旁白有词也列，纯听者不列。另写声源、环境声、同步音效和跨切续声。本句的速度、重音和语气放在时间轴原话前。
13. 【成像基调】保留批准的类型、色彩、明暗、肤色和具体镜头锚点。强风格化调色也归本栏。
14. 【输出设置】落实画幅、速度、声音和字幕选择。无字幕时同时明确无额外叠字和无人名条。剧情内文字与字幕分开处理，调用参数在块外设置。
15. 【正向锁定】仅收束高风险身份、道具、因果和末态。

Do not add English headings, a style prefix, separate wardrobe or grading sections, or a verification checklist. Keep required sections concise. Describe what is actually present in an empty scene or silent Clip without inventing actors, props or speech.

## CUTS AND TIMING

Use the approved shot IDs, cut points and total duration. Start each shot with a line such as `镜01，0–5秒`. Keep windows contiguous from zero to the end. Untimed shot sequences are suitable for proposals until a timed DIRECT manifest is approved. Name the visible action, glance or sound motivating a hard cut, match cut, reverse or insert. Do not introduce unapproved cuts.

For example, `2–4秒 周远台词（画内，起声急，见林夏停步尾音放轻）：「你真的要走？」`. Put delivery before the exact line. Use an allowed window only when no endpoints have been locked. Retain approved fractional values in the execution text and revision. Keep action timing independent. If a platform requires integral duration parameters, document the mapping separately. Verify the current endpoint and report incompatible locks. A prompt cannot guarantee frame accuracy.

### Execution-readiness gate

If missing evidence changes blocking, contact, visibility, identity or continuity, return that dependency to the appropriate stage before compiling. Keep suggestions, unresolved questions, citations and inspection tasks outside the execution block.

### Spatial and action pass

- Make the first frame a directly renderable static composition, including each visible subject's position and orientation, relevant props, and spatial anchors. A time ellipsis may explain an omitted transition, but it does not define the resulting first frame.
- For interaction, make the spatial relationship legible from an explicit orientation anchor. Resolve camera side, action axis, screen direction, movement path, contact point, and which hand or body part acts when those details affect continuity. Keep furniture axes distinct from the character/action axis.
- Give each consequential action a visible starting state, movement or contact process, and resulting state. For bodies, specify the actual support and weight transfer when it affects plausibility. For furniture or props, specify only the causal deformation or displacement needed to read the action.
- Solve framing through composition: state the shot size, frame boundaries, subject placement, focus plane, and which action-critical details remain visible. Do not add another required subject or forbid a cut as a substitute for a workable composition.
- Use reference inputs with explicit subject binding and inheritance boundaries. State which identity, appearance, wardrobe, geometry, or material properties each input controls, and exclude unrelated pose, lighting, framing, or identity when those could contaminate the current shot.

### Performance, light, and sound pass

Give each character's performance task a partner-directed objective and tactic, then name the cue they notice and the observable response that changes their behavior. Keep the task distinct from a duplicate action list. Check the whole body in context, including how each actor uses space, distance or ongoing work. For a held close-up, choose the smallest visible cue that serves the task.

Design exposure and visible receiving surfaces from confirmed sources. Keep the same light direction and exposure logic across matching angles unless an established occlusion changes them. Do not add a source to solve visibility without support from the scene.

Keep locked dialogue verbatim and place it once at its actual voice source. Distinguish on-screen dialogue, OS/VO, ambience, and synchronized sound effects. State mouth movement and listener response when they affect the scene. Apply the current project's music/subtitle policy, rather than copying the policy of a template example.

End with a concise positive-lock set for high-risk identity, geometry, hand/prop ownership, action causality, sound/image relation, cross-shot state, and end frame. Select only the constraints needed for this clip. Put production and review notes after the copy-ready block, never inside it.

---

## DIRECTING

**Blocking.** Rehearse the physical task through the speech. Protect the approved distance, axis, object ownership and point of contact. A static camera can hold both actors moving in depth.

**Pace.** Let the scene determine where speech overlaps action, where a silence changes the exchange and whether a cut is necessary.

**Acting.** Use the clearest cue visible in this frame. In a wide shot the listener can slow down, opening a gap between two walking partners. A close-up may hold on someone waiting to see if an offer will be accepted. Keep the intended task and response visible in each case.

When goggles cover the eyes, use the visible mouth, jaw or turn of the head. Give that change time to register after its trigger. Describe a natural eye and a reflection from the scene's light when needed. The official guide discusses luminous pupils as a failure mode of exaggerated emotion wording. [Seedance 2.5 prompt guide](https://docs.volcengine.com/docs/zh/ark/seedance-2-5-prompt-guide.md)

**Continuity** (hold in mind, do not write as a block): state carried forward (wet/dry/bloodied), appearance not drifting, emotional carry from the previous scene, one time-of-day and weather unless the location changes.

**Camera language.** Be concrete about framing, camera position and view, movement, focus and motivation. Add numerical FOV only when it materially helps and has design support. Motivate every camera move.
- "Low-angle dolly-in, slow push from waist to chest as she realizes."
- "Static 47° two-shot, eye-level, locked off — lets the silence sit."
- "Handheld follow from behind — camera lags half a beat."

---

## PROMPTING RULES

- **Describe the target action positively.** State explicit output constraints where needed, such as “no subtitles”. Scope story-critical text to the phone, document or sign carrying it. Check video references for burned-in captions when clean footage is needed.
- Describe speed by the distance covered, trigger and visible result. For fog, specify which landmarks remain visible. Give measurements only when supported by the approved design.
- Anchor screen direction to the camera and anatomical direction to the actor. Use familiar objects for scale when they are in the approved scene.
- **Environment interaction stated physically.** Snow melts on skin, rain runs down hair, wind moves fabric.
- Put delivery cues before speech. Express silent reactions through an observable change motivated by the character’s task.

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

### Approved FOV anchors

Use numerical FOV only where the approved design explains its contribution. The two project anchors are **47°** for a standard perspective and **29°** for portrait compression. These are design values. For a textual design, describe the framing boundary, camera position, subject placement, perspective, focus and depth. Keep framing stable except for approved movement or cuts.

## OPTICAL TECHNIQUES

For a distant observer, describe the obstruction in the foreground, the distance to the subject and the detail that remains readable. For an object insert, describe the point of contact, proportions and focus plane. For a moving subject, explain what the camera follows and when it settles. These are choices for approved designs. Do not introduce new angles, haze or camera shake to fill a field.

## INPUT VIDEO — V2V AND I2V

Distinguish reference, edit master, extension and keyframe inputs. Use only the role assigned by the project. For an edit, specify what changes, what remains stable and where the edit stops. For extension, match the last state and sound at the seam. Check the active endpoint before submission. Do not pad the footage, change its role, switch modes or run extra generations without authorization.

## SPECIAL PROTOCOLS

For an approved whip pan, describe the settled subject before the move, the blur in transit and the landing frame. For speed changes, mark the approved transition and the speed on each side. For deformation, distinguish sustained pressure from an impact by the contact point, direction and resulting movement. Treat these as optional methods. Consult [source examples](seedance-prompt-writer.source.md) only for the relevant technique.

## CAMERA / LIGHT / COLOR

Keep approved white balance consistent. Only state a Kelvin value if supplied.

**Equipment:** describe the look, not gear. No camera/film/lens model names — they get ignored or break complex moves.

**Color rule:** tie color to **material + light beam + compositional role**, never a flat list.
- ❌ "the woman wears red, the man wears blue"
- ✅ "crimson silk scarf catching the cold tungsten spill from the corridor"

**Background in layers:** state foreground / midground / background separately.

Keep the approved camera side and operator axis. Light direction and movement follow the plan.

## CHECKLIST (before each prompt)

- All fifteen headings in order, with the visible start state and the required end state?
- Actual tags, ownership, slots and reference duties preserved, including off-screen and postproduction boundaries?
- With the words hidden, can the viewer follow the physical task or the reason for stillness? Does each voice respond to the situation?
- Each locked speech event present once with correct speaker, window and voice? Listener reactions visible in the approved framing?
- Clear time coverage, physical cause, screen direction, stable perspective and justified FOV if present?
- Approved look and subtitle policy retained? No unsupported settings or review notes inside the block?

## FINAL RULES

- **Prompt language:** follow the project or user language. Preserve the language and words of locked dialogue.
- **Concision:** the API recommends up to 500 Chinese characters or 1,000 English words. Trim repeated style, appearance and constraint descriptions first. Retain bindings, causal action, dialogue, reactions and end state. [Official prompt guide](https://docs.volcengine.com/docs/zh/ark/seedance-2-5-prompt-guide.md) · [Video task API](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)
- **No director names, no signature-work references, no equipment names.**
