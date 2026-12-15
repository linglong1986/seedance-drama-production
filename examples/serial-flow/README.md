# E06 同场两段从预排到交付

本例沿用 [E03](../E03/locked.md) 的故事，独立建立[锁稿](locked.md)、[节拍表](beats.json)和[场景表](scene.json)。首段拍到罗姨抵住围裙。第二段从相同手位切到近景，只能引用上一段已验收、已遮头的静帧。目录内只有输入和待审模板，没有视频、审批记录或生成授权。

## 1. 预排与首段候选

在仓库根目录安装 `requirements-media.txt`，准备 FFmpeg 和 ffprobe。以下命令在独立副本里运行，`direct_batch.py` 会调用已登录的 Codex CLI 写提示词。只想离线验证时，直接运行文末的测试。

```sh
mkdir -p work
cp -R examples/serial-flow work/E06
cd work/E06
python ../../tools/scene_plan.py scene.json E06-01.json E06-02.json --write
python ../../tools/direct_batch.py project.sqlite E06-01.planned.json E06-02.planned.json
```

核对首段为 `FIRST`，第二段为 `draft_prompt`。只要还存在预排稿，批量命令就会返回非零状态。先排除其他报错。后续只在获准提交时保留对应候选的完整 `binding`，写入回片清单。不要从新版本倒推旧记录。

## 2. 分段验收与接镜

按[回片清单和台账格式](../../references/serial-delivery.md)建立 `a.json`。登记库为 `project.sqlite`，组为 `E06`，仅列 `E06-01.planned.json`、实际回片 `A.mp4` 和该次提交的 `binding`。

```sh
python ../../tools/episode_delivery.py scan a.json qc-a
cp qc-a/review.template.json qc-a/review.json
```

检查抽样页、原片和声音，在复核文件中据实填写 `burned`、D01 的 `actual_ms` 和问题记录，运行 `python ../../tools/episode_delivery.py audit qc-a qc-a/review.json`。只有字幕验收通过、实际表演和接戏都已确认，才把首段回片及 `accepted=true` 写入 `scene.handoffs.json`。保留场景指纹、视频指纹、原始绑定、`qc-a/scan.json` 和 `qc-a/review.json` 的对应关系。

```sh
python ../../tools/seam_frame.py sheet A.mp4 tail.png --registry project.sqlite --scene scene.json --previous E06-01 --target E06-02
```

按实际尾段选择围裙稳定、手位清楚的帧。以下帧号、人数和原图像素坐标仅示意，必须逐人实测并覆盖所有可见头部。

```sh
python ../../tools/seam_frame.py mask A.mp4 AB.png --registry project.sqlite --scene scene.json --previous E06-01 --target E06-02 --index 187 --people 2 --head 姚宁=258,486,108 --head 罗姨=762,442,96
python ../../tools/seam_frame.py verify A.mp4 AB.json --previous E06-01 --target E06-02
python ../../tools/visual_assets.py checks still.template.json
```

人工核图后，在台账的 `links.E06-02` 登记 `frame` 为 `AB.json`，`sha256` 取 PNG 指纹，确认通过再填 `reviewed=true`。将 [still.template.json](still.template.json) 另存为 `still.json`。按实证填写 `approval_refs` 和 `quality_report`，后者记录 `method=IMAGE_REVIEW`、`reviewer`、PNG 的 `sha256` 和上一步列出的 `checks`。全部检查通过并获批后方可标记 `APPROVED`。

## 3. 新版本绑定

复制第二段的预排清单，将副本中的 `revision` 改为 `R2`，将 `final` 改为未占用的 `E06-02.R2.txt`。保留 R1 和首段的所有文件。上传顺序见 [uploads.json](uploads.json)。

```sh
cp E06-02.planned.json E06-02.R2.source.json
# 在 E06-02.R2.source.json 中完成上述两项修改后继续
python ../../tools/visual_assets.py register assets.json still.json approved.json
python ../../tools/visual_assets.py bind approved.json E06-02.R2.source.json uploads.json E06-02.R2.json
python ../../tools/direct_batch.py project.sqlite E06-01.planned.json E06-02.R2.json
python ../../tools/seam_gate.py scene.json E06-02 --registry project.sqlite --manifest E06-02.R2.json
```

批量命令会选中 R2 并复用首段。核对第二段为 `FRAME_BOUND`，`@image1` 与实传的灰圆 PNG 一致。它只提供站位、手位、持物与光向参考。复核与生成授权仍需独立完成。

## 4. 完整播序与原片直链

第二段回片后按第 2 步单独扫描和复核，使用新目录、R2 清单与对应绑定，实听 D02。接戏通过后，在原台账的 `clips.E06-02` 登记本段记录和 `used_frame_sha256`，取实际绑定的 AB.png 指纹。保留 A 的记录和接镜链接。

建立 `episode.json`，在同一组中先列首段 R1，再列第二段 R2，均保留各自的原片路径和绑定。运行下列命令，整集复核文件须按每个原片指纹核实，补齐实听时码。

```sh
python ../../tools/episode_delivery.py scan episode.json qc-all
cp qc-all/review.template.json qc-all/review.json
# 逐段完成画面和声音复核后继续
python ../../tools/episode_delivery.py audit qc-all qc-all/review.json
python ../../tools/episode_delivery.py report episode.json qc-all qc-all/review.json
```

打开 `qc-all/交付/index.html`，逐段直链原片。分段字幕和整章外挂字幕位于 `qc-all/交付/E06/`。保留原片与页面的相对位置。若首段实长 8 秒、D02 实听从本段第 4 秒开始，整章字幕从第 12 秒显示 D02。

## 离线验证

在仓库根目录运行 `python -m unittest discover -s tests -p test_scene_groups.py -k serial_example -v`。测试使用离线写稿替身、临时合成的无人物色块视频和模拟复核记录，验证预排、绑定、末段验收、错序拦截与字幕偏移。测试不会调用生成平台，模拟记录不作生产证据。
