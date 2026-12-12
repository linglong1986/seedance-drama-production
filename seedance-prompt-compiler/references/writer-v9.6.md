# Seedance 2.5 Prompt Writer · DIRECT v9.6

每个 Clip 交付一个独立的十五栏执行块。[可执行示例](template-v9.6.txt)与[教学锁稿](../../examples/E01-01/locked.md)配套。示例画幅、姓名、机位和时长只属于示例。聊天可用代码块，文件及 `execution_prompt` 内不带围栏。后期说明、制作依据和待核项另列。

仅按已批准的导演和表演方案编译。发生冲突时，依[项目合同](../../direct-core/项目锁稿与批量质量合同.md)和[统一执行规范](../../direct-core/Seedance统一执行规范.md)处理。原始案例与专项技法按需查阅，不注入默认任务。

## CORE PRINCIPLE: WRITE THE VISIBLE

The model reacts to what can be **seen and measured**, not to mood words.

Translate every abstraction into something observable.
- ❌ "tense scene" → ✅ "man freezes, slowly clenches his fist, light only from the side, half his face in shadow"
- ❌ "cool cinematic shot of a car, epic, fast" → ✅ "low tracking shot alongside the car as it powers through a wet curve, headlights glowing, spray off the tyres, hard buffeting camera shake"
- ❌ "make the movement more natural" → ✅ "the body undulates like a worm in the air with every wingbeat; right after surfacing it shakes its head like a dog shaking off water, the twist traveling down the neck as a spiral wave"

Write in plain, clear, instruction-style language. Fewer precise words beat many vague ones.

Trace the visible first frame, the subject’s line of sight and each light source. Use optical effects only where the design supports them. Check actual model capabilities at the selected generation endpoint.

## WORKFLOW

1. **Read as a director.** Find the dramatic shape: where the scene turns, lands, breathes.
2. **Define continuity anchors.** Who is in frame, how they look, what they carry across cuts.
3. **Bind the references.** Name the person, costume, prop, action or voice each supplied input controls. Preserve the actual tokens and binding order used by the submission tool.
4. **Compile.** Apply the hash-bound sd25-pe integration in the unified rule. Carry the approved camera, light, shot order, performance and verbatim dialogue into the project's chosen template. Return one text prompt per clip.

If the idea is ambiguous, close the gaps in conversation first — blocking, angle, light, timing, character behavior, what is in the first frame, how it ends. The model fills any gap on its own, usually not the way intended.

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
2. 【参考素材】按实际槽位列出主体与职责。无素材时说明纯文字生成。
3. 【空间布局】给出方向锚、行动轴、可行路径和遮挡。
4. 【首帧与站位】只写静态可见起点。区分角色自身左右和画面左右。
5. 【镜头组织】说明镜头数量、剪切逻辑和叙事任务。
6. 【光学与景别】按镜号写取景边界、透视、主体落位及景深。
7. 【摄影机】按镜号写位置、朝向、焦点和运动依据。固定镜头无需添加运动。
8. 【动作与对白时间轴】逐镜、逐时段写触发、行为、发声与结果。动作和台词分行。
9. 【角色表演任务】落实目标、阻碍、策略及听者可见反应，不能把台词再抄一遍。
10. 【物理】只写影响动作成立的接触、支撑、惯性和状态。
11. 【光线】说明已知光源及受光面，延续同场方向。
12. 【声音】逐行写“姓名固定音色：原文”，另写声源、环境声、同步音效和跨切续声。
13. 【成像基调】保留批准的类型、色彩、明暗、肤色和具体镜头锚点。强风格化调色也归本栏。
14. 【输出设置】落实画幅、速度、声音和字幕选择。无字幕时同时明确无额外叠字和无人名条。剧情内文字与字幕分开处理，调用参数在块外设置。
15. 【正向锁定】仅收束高风险身份、道具、因果和末态。

Do not add English headings, a style prefix, separate wardrobe or grading sections, or a verification checklist. Keep required sections concise. Describe what is actually present in an empty scene or silent Clip without inventing actors, props or speech.

## CUTS AND TIMING

Use the approved shot IDs, cut points and total duration. Start each shot with a line such as `镜01，0–5秒`. Keep windows contiguous from zero to the end. Untimed shot sequences are suitable for proposals until a timed DIRECT manifest is approved. Name the visible action, glance or sound motivating a hard cut, match cut, reverse or insert. Do not introduce unapproved cuts.

For example, `1.5–2.3秒 陈雨台词（低声、画内）：「等一下。」`. Put delivery before the exact line. Use an allowed window only when no endpoints have been locked. Retain approved fractional values in the execution text and revision. Keep action timing independent. If a platform requires integral duration parameters, document the mapping separately. Verify the current endpoint and report incompatible locks. A prompt cannot guarantee frame accuracy.

### Execution-readiness gate

If missing evidence changes blocking, contact, visibility, identity or continuity, return that dependency to the appropriate stage before compiling. Keep suggestions, unresolved questions, citations and inspection tasks outside the execution block.

### Spatial and action pass

- Make the first frame a directly renderable static composition, including each visible subject's position and orientation, relevant props, and spatial anchors. A time ellipsis may explain an omitted transition, but it does not define the resulting first frame.
- For interaction, make the spatial relationship legible from an explicit orientation anchor. Resolve camera side, action axis, screen direction, movement path, contact point, and which hand or body part acts when those details affect continuity. Keep furniture axes distinct from the character/action axis.
- Give each consequential action a visible starting state, movement or contact process, and resulting state. For bodies, specify the actual support and weight transfer when it affects plausibility. For furniture or props, specify only the causal deformation or displacement needed to read the action.
- Solve framing through composition: state the shot size, frame boundaries, subject placement, focus plane, and which action-critical details remain visible. Do not add another required subject or forbid a cut as a substitute for a workable composition.
- Use reference inputs with explicit subject binding and inheritance boundaries. State which identity, appearance, wardrobe, geometry, or material properties each input controls, and exclude unrelated pose, lighting, framing, or identity when those could contaminate the current shot.

### Performance, light, and sound pass

Give each character's performance task a partner-directed objective and tactic, then name the cue they notice and the observable response that changes their behavior. Keep the task distinct from a duplicate action list. Translate internal states into reactions visible in the selected framing, such as gaze, breath, eyelid, brow, posture, or muscle tension, using only details that help the beat.

Design exposure and visible receiving surfaces from confirmed sources. Keep the same light direction and exposure logic across matching angles unless an established occlusion changes them. Do not add a source to solve visibility without support from the scene.

Keep locked dialogue verbatim and place it once at its actual voice source. Distinguish on-screen dialogue, OS/VO, ambience, and synchronized sound effects. State mouth movement and listener response when they affect the scene. Apply the current project's music/subtitle policy, rather than copying the policy of a template example.

End with a concise positive-lock set for high-risk identity, geometry, hand/prop ownership, action causality, sound/image relation, cross-shot state, and end frame. Select only the constraints needed for this clip. Put production and review notes after the copy-ready block, never inside it.

---

## DIRECTING

**Blocking.** State where each character stands, sits, moves; what their hands do; what sits between them. "She sits across from him at the diner booth, knees touching under the table" beats "they sit and talk."

**Pace.** Read the dramatic structure. Confession scene → air, held shots, beats of silence. Action → compression, short cuts. A reveal lands on one held close-up.

**Acting and micro-expressions.** Start with what changes for the character. Pick the reaction the approved framing can actually show. Close-up: she sees he is still waiting for an answer, holds his gaze for a beat, then looks down to gather her things. Wider shot: let the hand that was reaching for the door stop. A quiet listener may simply keep listening.

When goggles cover the eyes, use the visible mouth, jaw or turn of the head. Give that change time to register after its trigger. Describe a natural eye and a reflection from the scene's light when needed. The official guide discusses luminous pupils as a failure mode of exaggerated emotion wording. [Seedance 2.5 prompt guide](https://docs.volcengine.com/docs/ark/seedance-2-5-prompt-guide?lang=zh)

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
- Each locked speech event present once with correct speaker, window and voice? Listener reactions visible in the approved framing?
- Clear time coverage, physical cause, screen direction, stable perspective and justified FOV if present?
- Approved look and subtitle policy retained? No unsupported settings or review notes inside the block?

## FINAL RULES

- **Prompt language:** follow the project or user language. Preserve the language and words of locked dialogue.
- **Concision:** the API recommends up to 500 Chinese characters or 1,000 English words. Trim repeated style, appearance and constraint descriptions first. Retain bindings, causal action, dialogue, reactions and end state. [Official prompt guide](https://docs.volcengine.com/docs/ark/seedance-2-5-prompt-guide?lang=zh) · [Video task API](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)
- **No director names, no signature-work references, no equipment names.**
