# 数字人接入研究和开发计划

本文记录当前 LiveTalking 数字人方案的研究结论、远端版本对比、真实音频流接入方式、输出控制方式，以及后续接入 `gzhu-robot` 的开发计划。

## 当前目标

核心目标是在屏幕上显示一个可透明叠加的数字人，让它覆盖在 PPT 或其他展示内容上方，并由外部模块输入音频流驱动嘴型。

当前推荐边界：

| 模块 | 职责 |
| --- | --- |
| `LiveTalking` | 加载 avatar，接收音频流，推理嘴型，生成视频帧，输出透明或不透明音视频。 |
| `tts-seed` / `robot-tts` | 根据文本生成音频，把 PCM 音频流推给 LiveTalking。 |
| `ppt-ctrl` | 管理 PPT 放映窗口和数字人 overlay 窗口的位置、大小、显示和隐藏。 |
| `orchestrator` | 串联 PPT、TTS、LiveTalking session、显示窗口生命周期。 |
| `testclient` | 本地验证工具，包含测试 TTS、Web 预览和 Electron overlay。 |

## 当前分支和远端状态

当前主要开发分支：

```text
motion-clip-scheduler
HEAD: 977b5de feat: add fake mouth motion control and integration docs
```

远端状态：

| 对比对象 | 结论 |
| --- | --- |
| `remote3/main` | 本文档整理前，当前分支与 `remote3/main` 内容一致，没有代码内容差异。`remote3/main` 是快照提交，提交历史不同但文件树相同。本文档和 README 入口是本次新增。 |
| `remote2/main` / `remote2/motion-clip-scheduler` | 当前本地分支领先 3 个提交，主要包含 fake mouth motion 控制、API 文档刷新、ppt-ctrl 接入文档。 |
| 本地 `main` | 仍停在较旧的 PR 合并点，不适合作为当前接入基线。 |

当前未合入的实验内容已暂存到 stash：

```text
stash@{0}: wip wav2lip enhance research before integration plan
```

这些内容包括 Wav2Lip 96/GAN 探索、packed runtime/memmap/preload、部分 MuseTalk 修正、文档移动和双轨 alpha WebRTC 清理。它们属于研究方向，当前接入方不要按已发布能力依赖。

## 当前包含的优化

当前主线已经包含这些可用优化：

| 优化 | 状态 | 说明 |
| --- | --- | --- |
| 统一 alpha 输出接口 | 已合入 | 本机走 `/alpha/ws`，远程透明显示走 `/alpha/webrtc/packed_offer`。 |
| packed alpha WebRTC | 已合入 | color 和 alpha 放在同一条视频轨，减少双轨同步问题，适合远程透明显示。 |
| alpha WebSocket 输出 | 已合入 | 本机 overlay 可直接收 alpha 帧，避开本机 WebRTC 编码开销。 |
| avatar-local 多动作格式 | 已合入 | 一个 avatar 目录内管理 `idle`、`speaking` 多段原子动作。 |
| 动作编排和素材选择 | 已合入 | 支持按状态、权重、避免重复等规则选择动作素材。 |
| 伪音频动嘴开关 | 已合入 | 可在无真实音频时模拟说话，用于演示和暖场。 |
| Web/overlay 测试客户端 | 已合入 | 可验证 TTS 输入、视频显示、音频播放开关。 |
| 接口文档和 ppt-ctrl 接入方案 | 已合入 | 已写入 `docs/API-PROTOCOL.md` 和 `docs/GZHU-PPT-CTRL-INTEGRATION.md`。 |
| packed runtime / memmap | 已合入，默认关闭 | 可用 `tools/pack_motion_runtime.py` 生成 `packed/*.npy`，运行时按配置启用。 |
| 动作缓存 / 预加载 / 预取 | 已合入，默认关闭 | 可降低多动作素材切换时的 PNG 解码卡顿，缓存大小和预加载数量可配置。 |

当前主线没有包含这些实验优化：

| 优化 | 状态 | 原因 |
| --- | --- | --- |
| Wav2Lip 96 / GAN 路线 | 未合入主线 | 属于模型质量对比实验，不应影响当前交付主线。 |
| MuseTalk 修正和对比 | 未合入主线 | 仍需要独立实验分支验证稳定性和效果。 |
| 音频输出设备选择 | 未实现 | 目前只有播放开关，没有指定扬声器设备能力。 |

保留建议：

| 能力 | 建议 |
| --- | --- |
| packed runtime / memmap | 已作为可选性能能力保留，但不作为当前默认运行方式。它改变 avatar 运行资产格式和部署体积，需要单独验证加载速度、内存、磁盘大小和故障回退。 |
| 动作预加载 / 预取缓存 | 已作为可选运行时能力保留，采用有限缓存和后台加载。默认值保守，避免启动占用过高内存或在前台播放时抢资源。 |
| Wav2Lip 96 / GAN / MuseTalk 对比 | 保持实验分支，不进入当前接入主线。它们属于模型路线选择，会影响制作流程、模型依赖和最终效果。 |

因此，当前接入 `ppt-ctrl` 不依赖 packed runtime、memmap 或预加载能力。它们作为 LiveTalking 内部优化存在，只要不改变 `/alpha/input/audio` 和显示输出接口，`ppt-ctrl` 对接方式不需要变化。

## 已有能力

### 输入能力

| 输入方式 | 接口 | 使用场景 |
| --- | --- | --- |
| 外部音频流驱动 | `GET /alpha/input/audio` WebSocket | 生产接入主路径，TTS 生成音频后直接推 PCM。 |
| 文字驱动 | `POST /alpha/speak` | 快速测试，由 LiveTalking 调用 robottts 兼容 TTS。 |
| 伪音频动嘴 | `GET/POST /alpha/mouth_motion` | 没有真实音频时模拟嘴部运动，用于演示和暖场。 |
| legacy 音频文件 | `POST /humanaudio` | 原 LiveTalking 兼容接口，当前不是推荐主链路。 |

生产接入应使用 `/alpha/input/audio`，因为它直接以真实音频驱动嘴型和说话状态。`/alpha/mouth_motion` 只适合无音频时的状态表现，不代表真实 TTS 输出效果。

### 输出能力

| 输出方式 | 接口 | 特点 |
| --- | --- | --- |
| packed alpha WebRTC | `POST /alpha/webrtc/packed_offer` | 远程透明显示主路径，单视频轨左半 color、右半 alpha，带 WebRTC audio track。 |
| alpha WebSocket | `GET /alpha/ws` + `GET /alpha/audio` | 本机 overlay 推荐路径，直接输出 alpha 帧和 PCM，避开本机 WebRTC 编码开销。 |
| 普通 WebRTC | `POST /offer` | 原始不透明输出，适合只要普通视频的场景。 |
| 双轨 alpha WebRTC | `POST /alpha/webrtc/offer` | color 和 alpha 分两条视频轨，主要用于调试。 |

### 动作能力

当前支持 avatar-local motion 格式：

```text
data/avatars/<avatar_id>/motion.json
data/avatars/<avatar_id>/motions/idle/<action_id>/
data/avatars/<avatar_id>/motions/speaking/<action_id>/
```

`idle` 和 `speaking` 可以各自包含多个原子动作。运行时根据状态选择素材，常用策略是 `weighted_no_repeat`。素材的 `play_mode` 控制播放方向，例如 `forward`、`pingpong`、`reverse`。策略负责选哪段素材，`play_mode` 负责这一段素材怎么播。

## 真实音频流接入协议

推荐输入目标：

```text
ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

WebSocket 流程：

```text
TTS -> LiveTalking: TEXT start
LiveTalking -> TTS: TEXT started
TTS -> LiveTalking: BINARY PCM chunks
TTS -> LiveTalking: TEXT end
LiveTalking closes websocket
```

`start` 消息：

```json
{
  "type": "start",
  "task_id": "demo-001",
  "text": "这段音频由外部 TTS 生成。",
  "sample_rate": 16000,
  "channels": 1,
  "sample_width": 2
}
```

音频 chunk：

```text
PCM little-endian
推荐 16000 Hz / mono / signed 16-bit / sample_width=2
```

`end` 消息：

```json
{"type": "end", "task_id": "demo-001", "reason": "completed"}
```

LiveTalking 内部处理：

```text
PCM bytes
  -> float32 audio
  -> 多通道取第一个通道
  -> 必要时重采样到 avatar.sample_rate
  -> 按 avatar.chunk 切成固定音频块
  -> put_audio_frame(...)
  -> ASR/audio feature
  -> Wav2Lip/MuseTalk 嘴型推理
  -> 视频输出队列
```

状态控制：

| 控制点 | 行为 |
| --- | --- |
| `interrupt=1` | 收到 `start` 时先打断当前说话，适合实时播报。 |
| `interrupt=0` | 不主动打断当前队列，适合排队播放。 |
| `start.status` | 第一块音频会携带 `status=start`，用于进入 speaking 状态。 |
| `end.status` | 最后一块音频会携带 `status=end`，用于回到 idle 状态。 |

短音频会造成状态频繁切换和嘴部抖动，推荐 TTS 端按句子或短段落稳定推流，并尽量保持连续 PCM chunk。

## 音频输出和设备控制

当前音频有三类位置：

| 位置 | 内容 | 当前控制方式 |
| --- | --- | --- |
| TTS 服务 | 原始合成音频 | 由 `tts-seed` / `robot-tts` 控制是否本地播放或只推流。 |
| LiveTalking | 接收音频并随视频输出 | `/alpha/audio` 输出 PCM；WebRTC 输出 audio track。 |
| 显示端 overlay/Web | 播放 LiveTalking 输出音频 | `LIVETALKING_PLAY_AUDIO=1` 或 `VITE_ALPHA_PLAY_AUDIO=1`。 |

避免重复声音的原则：

```text
同一段 TTS 音频只选一个播放端。
```

常见配置：

| 场景 | 建议 |
| --- | --- |
| PPT 现场只需要一个扬声器播放 | 让 overlay 播放 LiveTalking 输出音频，TTS 服务只负责推流。 |
| 已有机器人硬件负责播音 | overlay/Web 设置不播放音频，只显示数字人画面。 |
| 调试 lipsync | 可以短时间同时打开 TTS 端和 LiveTalking 端音频，用于排查延迟，但正式运行关闭一个。 |

当前限制：

| 能力 | 状态 |
| --- | --- |
| 是否播放音频 | 已支持，布尔开关。 |
| 指定输出设备 | 未实现。 |
| WebRTC 音频设备选择 | 需要在浏览器/Electron 端增加 `HTMLMediaElement.setSinkId(deviceId)`。 |
| WS PCM 音频设备选择 | 当前接到 `AudioContext.destination`，不能直接指定设备；需要改为通过 hidden audio/media stream 或平台音频桥接。 |

建议新增配置：

```text
LIVETALKING_PLAY_AUDIO=0/1
LIVETALKING_AUDIO_OUTPUT_DEVICE_ID=<browser audiooutput deviceId>
VITE_ALPHA_PLAY_AUDIO=0/1
VITE_ALPHA_AUDIO_OUTPUT_DEVICE_ID=<browser audiooutput deviceId>
```

实现要求：

1. overlay/Web 枚举 `navigator.mediaDevices.enumerateDevices()`。
2. 请求一次媒体权限，让浏览器暴露可读设备标签。
3. packed WebRTC 模式对 hidden `<audio>` 调用 `setSinkId(deviceId)`。
4. alpha WS 模式如需选设备，需要把 AudioWorklet 输出改成可路由的 media element，或在 Electron 主进程使用系统音频 API。
5. 文档中明确 `deviceId` 是显示端本机的设备 ID，和 LiveTalking 推理机无关。

## 接入 gzhu-robot 还需要的改变

### LiveTalking

当前接口已满足基本真实音频流驱动。建议补齐：

| 改动 | 原因 |
| --- | --- |
| 增加显示端音频设备选择 | PPT 场景常常需要指定 HDMI、USB 声卡或会议设备。 |
| 增加统一状态接口 | 返回 session、speaking、fps、输出连接数、最近音频输入状态，便于 orchestrator 健康检查。 |
| 强化日志字段 | 每个 task_id 记录输入 chunk、输入字节、feed chunk、输出 fps、连接断开原因。 |
| 明确单 session 模式 | 当前业务只需要一个数字人，后端和 Web 按键语义应围绕默认 session 简化。 |
| 保留 fake mouth motion | 作为暖场和无音频演示能力，但不作为生产主链路。 |

### tts-seed / robot-tts

需要支持把合成音频推到 LiveTalking：

| 改动 | 内容 |
| --- | --- |
| 目标地址 | 支持 `target_hardware=ws://.../alpha/input/audio?...`。 |
| 流式协议 | 发送 `start` JSON、PCM binary chunks、`end` JSON。 |
| 音频格式 | 优先输出 16kHz mono PCM16 little-endian；如果内部是 24k/48k，可以在 TTS 端或 LiveTalking 端重采样。 |
| 播放策略 | 增加配置控制 TTS 端是否本地播放，避免和 overlay 重复。 |
| 错误处理 | 推流失败时上报 task 状态，orchestrator 可重试或降级。 |

### ppt-ctrl

`ppt-ctrl` 负责显示，不处理 TTS 和嘴型：

| 改动 | 内容 |
| --- | --- |
| `DigitalHumanManager` | 启停 overlay 进程，管理窗口位置、大小、置顶、鼠标穿透。 |
| `POST /digital-human/show` | 显示数字人，传入 LiveTalking URL、sessionid、输出模式、窗口布局。 |
| `POST /digital-human/hide` | 隐藏数字人。 |
| `POST /digital-human/layout` | 调整位置、大小、缩放、穿透和置顶。 |
| `GET /digital-human/status` | 返回进程、窗口、连接状态。 |

推荐显示链路：

```text
本机同屏: alpha WebSocket
远程显示: packed alpha WebRTC
```

### orchestrator

建议编排流程：

```text
1. POST LiveTalking /alpha/session
2. POST ppt-ctrl /digital-human/show
3. POST tts-seed /tts/task/start，并传 target_hardware=/alpha/input/audio
4. tts-seed 推 PCM 到 LiveTalking
5. overlay/WebRTC 显示透明数字人并按策略播放或静音音频
6. 页面结束时关闭 TTS 任务、隐藏 overlay、关闭 session
```

## 当前接入路径建议

### 最小可运行链路

```text
LiveTalking:
  --transport webrtc
  --model wav2lip
  --avatar_id <avatar_id>
  --alpha_output

overlay:
  LIVETALKING_SERVER=http://<livetalking-host>:8050
  LIVETALKING_OUTPUT=webrtc-packed 或 ws
  LIVETALKING_PLAY_AUDIO=0/1

tts-seed:
  target_hardware=ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

### 推荐生产路径

```text
orchestrator
  -> LiveTalking /alpha/session
  -> ppt-ctrl /digital-human/show
  -> tts-seed /tts/task/start

tts-seed
  -> LiveTalking /alpha/input/audio

ppt-ctrl overlay
  -> LiveTalking /alpha/webrtc/packed_offer 或 /alpha/ws
```

## 后续开发计划

### 阶段 1: 真实音频流基线验证，可选

目标：确认 `tts-seed` 可以像测试客户端一样驱动 LiveTalking。

当前计划跳过本阶段，直接进入阶段 2。前置假设是 `/alpha/input/audio` 协议已经足够明确，且后续联调时由 `tts-seed` 直接按该协议推真实 PCM 音频流。如果阶段 2 中发现音频链路异常，再回退补做本阶段验证。

任务：

1. 用临时配置启动 LiveTalking。
2. 用 `tts-seed` 发送 `target_hardware=/alpha/input/audio`。
3. 记录 task_id、PCM chunk、LiveTalking feed chunk、speaking/idle 状态切换。
4. 检查 overlay/Web 是否只播放一份声音。

交付：

```text
一份可复现命令
一段日志摘要
一份接入配置样例
```

### 阶段 2: ppt-ctrl 显示管理，下一步主任务

目标：让 PPT 服务能控制数字人窗口。

任务：

1. 在 `ppt-ctrl` 增加 `DigitalHumanManager`。
2. 增加 `/digital-human/show`、`/hide`、`/layout`、`/status`。
3. 支持本机 overlay 进程启动、停止、重启。
4. 支持窗口位置、尺寸、置顶、鼠标穿透配置。
5. 先只管理显示窗口，不在 `ppt-ctrl` 内实现 TTS 和嘴型逻辑。
6. overlay 输出模式默认按部署选择：同机用 `ws`，远程显示用 `webrtc-packed`。

交付：

```text
ppt-ctrl API
overlay 启停日志
PPT 上方显示验证
显示端配置样例
```

### 阶段 3: 统一编排

目标：由 orchestrator 统一控制 PPT、TTS、LiveTalking。

任务：

1. 创建或复用 LiveTalking session。
2. 调用 ppt-ctrl 显示 overlay。
3. 调用 tts-seed 推真实音频流。
4. 支持打断、取消、页面切换和隐藏数字人。

交付：

```text
一次完整课堂讲解流程
异常恢复策略
状态查询和日志链路
```

### 阶段 4: 音频输出设备选择

目标：可指定数字人声音从哪一个本机设备输出。

任务：

1. overlay/Web 增加音频设备枚举。
2. packed WebRTC audio track 支持 `setSinkId`。
3. 增加 `.env.example` 配置项和 UI/接口参数。
4. 明确 WS PCM 模式的设备选择方案，必要时优先让 packed WebRTC 承担带音频输出的场景。

交付：

```text
设备列表
设备 ID 配置
指定 HDMI/USB 声卡播放验证
```

### 阶段 5: 稳定性和性能

目标：满足透明显示、清晰度、稳定帧率。

任务：

1. 增加统一状态日志：输入音频、推理 FPS、输出 FPS、队列积压、连接状态。
2. 固定输出节奏，避免 Web/overlay 播放忽快忽慢。
3. 对远程显示评估硬件编码或更低带宽输出方案。
4. 对 Wav2Lip 贴回偏移继续评估固定框、更稳定的人脸检测和素材制作规范。

交付：

```text
性能报告
推荐分辨率和输出模式
问题复现脚本
```

## 当前结果

已完成：

1. 已回到当前主要开发分支 `motion-clip-scheduler`。
2. 已确认本次整理前，当前分支与 `remote3/main` 文件内容一致。
3. 已区分当前已交付能力和 stash 中未合入实验能力。
4. 已明确生产接入应使用 `/alpha/input/audio` 真实音频流。
5. 已明确 overlay/Web 的音频播放开关已有，指定输出设备尚未实现。
6. 已给出 `LiveTalking`、`tts-seed`、`ppt-ctrl`、`orchestrator` 四个模块的后续改造计划。

下一步直接进入阶段 2：先让 `ppt-ctrl` 能稳定显示、隐藏和调整数字人 overlay。真实音频流链路按现有 `/alpha/input/audio` 协议对接，联调时如果发现 TTS 推流不稳定，再补做阶段 1 的专门验证。
