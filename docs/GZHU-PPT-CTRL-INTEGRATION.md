# GZHU PPT 数字人接入现状

本文说明当前 `LiveTalking` 接入 `gzhu-robot` PPT 展示链路后的实际架构、数据流、模块改动和使用流程。接口字段、请求体和响应体定义见 [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md)。

当前显示方式：**浏览器页面级叠加**。

```text
浏览器打开 ppt-ctrl /classroom-overlay
  -> 页面里显示 Selkies PPT 桌面
  -> 页面里连接 LiveTalking packed WebRTC
  -> 浏览器 WebGL 合成透明数字人
```

容器内 GTK overlay、Electron 桌面 overlay、本机 alpha WebSocket 窗口方案不属于当前生产链路。

## 1. 原有架构数据流（无数字人）

数字人接入前，PPT 和 TTS 是两条相对独立的链路。

```mermaid
flowchart LR
  O[Orchestrator<br/>业务编排]
  P[ppt-ctrl<br/>FastAPI]
  LO[LibreOffice / UNO]
  S[PPT 放映画面]
  SK[Selkies<br/>远程桌面]
  B[浏览器 / 投屏端]
  T[tts-seed / robot-tts<br/>TTS 服务]
  A[音频播放端<br/>机器人/浏览器/系统声卡]

  O -- "REST<br/>/open /next /prev /goto /close" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映窗口" --> S
  S -- "桌面捕获" --> SK
  SK -- "HTTPS/WebRTC/WebSocket 桌面" --> B

  O -- "REST<br/>/tts/task/start" --> T
  T -- "音频输出" --> A
```

原有职责：

| 模块 | 已有职责 | 已有接口 |
| --- | --- | --- |
| orchestrator | 编排 PPT 控制和 TTS 任务 | 调用下游服务 |
| ppt-ctrl | 打开、翻页、跳转、关闭 PPT | `POST /open`、`/next`、`/prev`、`/goto`、`/close`、`GET /status` |
| LibreOffice / UNO | 实际放映 PPT | 本地 UNO，不对外暴露 |
| Selkies | 输出远程桌面 | 浏览器访问 Selkies 地址 |
| TTS | 文本转音频 | `/tts/task/start` |

## 2. 当前架构数据流（有数字人）

数字人接入后，新增 LiveTalking 和浏览器叠加层。TTS 音频不只用于播放，还会推给 LiveTalking 驱动嘴型。

```mermaid
flowchart LR
  O[Orchestrator<br/>业务编排]
  T[tts-seed / robot-tts<br/>TTS 服务]
  L[LiveTalking<br/>音频驱动数字人]
  B[浏览器 / 投屏端<br/>classroom-overlay]

  subgraph PCT[ppt-ctrl 服务]
    P[ppt-ctrl<br/>FastAPI]
    CP["/classroom-overlay<br/>浏览器叠加页"]
    SP["/selkies 代理"]
    LP["/livetalking 代理"]
  end

  subgraph Desk[ppt-ctrl 图形环境]
    LO[LibreOffice / UNO]
    S[PPT 放映画面]
    SK[Selkies<br/>远程桌面]
  end

  O -- "REST<br/>/open /next /prev /goto /close" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映窗口" --> S
  S --> SK

  O -- "REST<br/>/tts/task/start<br/>text + target_hardware" --> T
  T -- "WebSocket<br/>PCM16 mono 16kHz<br/>/alpha/input/audio" --> L

  B -- "GET<br/>/classroom-overlay" --> CP
  CP -- "iframe<br/>/selkies/" --> SP
  SP -- "HTTPS/WebSocket<br/>桌面代理" --> SK
  CP -- "POST<br/>/livetalking/alpha/webrtc/packed_offer" --> LP
  LP -- "POST<br/>/alpha/webrtc/packed_offer" --> L
  L -- "WebRTC<br/>packed video(color+alpha)<br/>audio track" --> B
```

浏览器页面内部：

```text
Selkies iframe 显示 PPT 桌面
+ LiveTalking packed WebRTC 视频轨
  - 左半：color
  - 右半：alpha
+ WebGL 合成透明数字人 canvas
+ 控制栏：连接、静音、缩放、日志
```

## 3. 当前已实现和已改动内容

### 3.1 LiveTalking

已实现：

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 音频流驱动 | 已实现 | `GET /alpha/input/audio` 接收 TTS 推来的 PCM。 |
| packed WebRTC 输出 | 已实现 | `POST /alpha/webrtc/packed_offer` 输出 color+alpha 单视频轨和 audio track。 |
| session 管理 | 已实现 | `POST /alpha/session` 创建/复用，`POST /alpha/close` 关闭。 |
| 状态查询 | 已实现 | `GET /api/admin/sessions`、`GET /api/admin/config`。 |
| 说话中断 | 已实现 | `POST /interrupt_talk`。 |
| 动作选择 | 已实现 | `GET /motion/clips` 查询素材，`POST /motion/select` 切换动作。 |
| 伪说话 | 已实现 | `GET/POST /alpha/mouth_motion`，仅用于联调或无真实音频场景。 |
| 文本朗读联调 | 已实现 | `POST /alpha/speak`，生产链路通常不用。 |

当前生产使用：

```text
/alpha/session
/alpha/input/audio
/alpha/webrtc/packed_offer
/api/admin/sessions
/interrupt_talk
/alpha/close
/motion/clips
/motion/select
```

### 3.2 ppt-ctrl

已有能力：

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| PPT 控制 | 已实现 | `/open`、`/next`、`/prev`、`/goto`、`/close`、`/status`。 |
| 浏览器叠加页 | 已实现 | `GET /classroom-overlay`。 |
| Selkies 代理 | 已实现 | `/selkies`、`/selkies/{path}`、`WS /selkies/websockets`。 |
| LiveTalking 代理 | 已实现 | `/livetalking`、`/livetalking/{path}`、`WS /livetalking/{path}`。 |

当前 `ppt-ctrl` 的数字人相关改动：

- 保留 `/classroom-overlay` 页面。
- `/classroom-overlay` 固定使用 LiveTalking packed WebRTC。
- 保留 `/selkies` 代理，让叠加页能加载 PPT 桌面。
- 保留 `/livetalking` 代理，让叠加页能同源访问 LiveTalking。

### 3.3 TTS / tts-seed / robot-tts

已实现或需要满足：

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| TTS task | 已有接口 | `POST /tts/task/start`。 |
| 音频推送 | 需要支持 | `target_hardware` 指向 LiveTalking `/alpha/input/audio`。 |
| 音频格式 | 当前约定 | PCM16 mono 16kHz，chunk 常用 40ms。 |

## 4. 当前接口状态

接口字段定义见 [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md)。本文只列状态。

### 4.1 LiveTalking 已实现接口

| 方法 | 路径 | 状态 | 当前用途 |
| --- | --- | --- | --- |
| `POST` | `/alpha/session` | 已实现 | 创建/复用数字人 session。 |
| `GET` | `/alpha/input/audio` | 已实现 | TTS 推 PCM 音频。 |
| `POST` | `/alpha/webrtc/packed_offer` | 已实现 | 浏览器叠加页拉数字人音视频。 |
| `GET` | `/api/admin/sessions` | 已实现 | 查询 session 和状态。 |
| `GET` | `/api/admin/config` | 已实现 | 查询启动配置。 |
| `POST` | `/interrupt_talk` | 已实现 | 中断当前说话。 |
| `POST` | `/alpha/close` | 已实现 | 关闭 alpha session。 |
| `GET` | `/motion/clips` | 已实现 | 查询动作素材。 |
| `POST` | `/motion/select` | 已实现 | 选择 idle/speaking 动作。 |
| `GET/POST` | `/alpha/mouth_motion` | 已实现 | 伪说话联调。 |
| `POST` | `/alpha/speak` | 已实现 | 文本朗读联调。 |

### 4.2 ppt-ctrl 已实现接口

| 方法 | 路径 | 状态 | 当前用途 |
| --- | --- | --- | --- |
| `GET` | `/health` | 已实现 | 服务存活检查。 |
| `GET` | `/status` | 已实现 | PPT 状态。 |
| `POST` | `/open` | 已实现 | 打开 PPT。 |
| `POST` | `/close` | 已实现 | 关闭 PPT。 |
| `POST` | `/next` | 已实现 | 下一页。 |
| `POST` | `/prev` | 已实现 | 上一页。 |
| `POST` | `/goto` | 已实现 | 跳转页，字段 `slide` 从 0 开始。 |
| `GET` | `/classroom-overlay` | 已实现 | 浏览器叠加页入口。 |
| `GET` | `/selkies`、`/selkies/{path}` | 已实现 | Selkies HTTP 代理。 |
| `WS` | `/selkies/websockets` | 已实现 | Selkies WebSocket 代理。 |
| `GET/POST/...` | `/livetalking/{path}` | 已实现 | LiveTalking HTTP 代理。 |
| `WS` | `/livetalking/{path}` | 已实现 | LiveTalking WebSocket 代理。 |

### 4.3 待实现接口

这些接口是规划接口，但当前代码没有实现：

| 方法 | 路径 | 状态 | 规划用途 |
| --- | --- | --- | --- |
| `POST` | `/digital-human/show` | 待实现 | 生成或广播浏览器叠加页显示配置。 |
| `POST` | `/digital-human/hide` | 待实现 | 通知显示端隐藏或断开数字人层。 |
| `POST` | `/digital-human/layout` | 待实现 | 设置数字人在浏览器页面内的位置和尺寸。 |
| `GET` | `/digital-human/status` | 待实现 | 查询显示端连接和布局状态。 |

当前使用时不要调用 `/digital-human/*`。

## 5. 当前启动流程

以下端口只是示例，按实际 `.env` 或部署环境调整。

### 5.1 启动 TTS

真实环境启动 `tts-seed` / `robot-tts`。本地测试可用 LiveTalking 测试客户端：

```bash
cd /path/to/LiveTalking/testclient
cp .env.example .env
TEST_TTS_PROVIDER=edge ./start-tts.sh
```

检查：

```bash
curl http://127.0.0.1:8036/health
```

### 5.2 启动 LiveTalking

```bash
cd /path/to/LiveTalking
cp .env.example .env
HF_ENDPOINT=https://hf-mirror.com ./entrypoint.sh
```

关键配置：

```env
LIVETALKING_HOST=0.0.0.0
LIVETALKING_PORT=8050
LIVETALKING_MODEL=wav2lip
AVATAR_ID=<avatar_id>
LIVETALKING_ALPHA_OUTPUT=1
```

检查：

```bash
curl http://127.0.0.1:8050/api/admin/config
curl -X POST http://127.0.0.1:8050/alpha/session \
  -H 'Content-Type: application/json' \
  -d '{"reuse":true}'
```

### 5.3 启动 ppt-ctrl / Selkies

`ppt-ctrl` 配置重点：

```env
PPT_PORT=8010
SELKIES_PROXY_URL=https://127.0.0.1:3100
SELKIES_PROXY_VERIFY_TLS=0
LIVETALKING_PROXY_URL=http://127.0.0.1:8050
LIVETALKING_PROXY_VERIFY_TLS=0
```

启动方式按 `gzhu-robot/src/ppt-ctrl` 的 README 和部署脚本执行。启动后检查：

```bash
curl http://127.0.0.1:8010/health
curl http://127.0.0.1:8010/status
```

## 6. 当前使用流程

### 6.1 打开 PPT

容器模式下 `path` 必须是容器内路径：

```bash
curl -X POST http://127.0.0.1:8010/open \
  -H 'Content-Type: application/json' \
  -d '{"path":"/workspace/runtime/course/demo.pptx"}'
```

翻页：

```bash
curl -X POST http://127.0.0.1:8010/next
curl -X POST http://127.0.0.1:8010/prev
curl -X POST http://127.0.0.1:8010/goto \
  -H 'Content-Type: application/json' \
  -d '{"slide":3}'
```

### 6.2 打开浏览器叠加页

```text
https://<ppt-ctrl-host>:<https-port>/classroom-overlay?readonly=1&max_height=720&fps=25&autoconnect=1
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `readonly=1` | PPT 桌面 iframe 不接收鼠标，前台只操作数字人。 |
| `max_height=720` | 请求数字人输出最大高度。 |
| `fps=25` | 请求数字人输出帧率。 |
| `autoconnect=1` | 页面加载后自动连接 LiveTalking。 |
| `x/y/width/height` | 可选，设置数字人初始位置和大小。 |

局域网访问通常要使用 HTTPS，否则 Selkies 页面可能提示 secure connection 错误。

### 6.3 推送音频驱动数字人

TTS task 中把 `target_hardware` 指向 LiveTalking：

```bash
curl -X POST http://127.0.0.1:8036/tts/task/start \
  -H 'Content-Type: application/json' \
  -d '{
    "task_id": "demo-001",
    "text": "你好，现在开始讲解这一页内容。",
    "voice_id": 0,
    "mode": "instruct2",
    "prompts": "请自然清晰地朗读。",
    "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?interrupt=1"
  }'
```

也可以由 TTS 直接按 WebSocket 协议推：

```text
GET ws://127.0.0.1:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
TEXT   {"type":"start","task_id":"...","sample_rate":16000,"channels":1,"sample_width":2}
BINARY PCM16 mono 16kHz chunk
BINARY PCM16 mono 16kHz chunk
TEXT   {"type":"end","task_id":"...","reason":"completed"}
```

### 6.4 查询状态和关闭

```bash
curl http://127.0.0.1:8050/api/admin/sessions
curl http://127.0.0.1:8010/status

curl -X POST http://127.0.0.1:8050/interrupt_talk \
  -H 'Content-Type: application/json' \
  -d '{"sessionid":"<sessionid>"}'

curl -X POST http://127.0.0.1:8050/alpha/close \
  -H 'Content-Type: application/json' \
  -d '{"sessionid":"<sessionid>"}'
```

## 7. 排障入口

| 现象 | 优先检查 |
| --- | --- |
| 叠加页打不开 | ppt-ctrl 是否启动；局域网访问是否使用 HTTPS。 |
| PPT 背景不显示 | 直接访问 Selkies 是否正常；`SELKIES_PROXY_URL` 是否正确。 |
| 数字人黑屏 | LiveTalking 是否启动；`LIVETALKING_ALPHA_OUTPUT=1`；`/alpha/webrtc/packed_offer` 是否成功。 |
| connected 但没有画面 | 浏览器控制台 WebRTC/ICE 日志；LiveTalking packed WebRTC 日志。 |
| 没声音或声音重复 | TTS 本地播放、浏览器 audio track、机器人硬件只保留一个播放端。 |
| 说话抖动 | TTS 推流是否连续；避免极短音频反复 start/end。 |
| FPS 不稳 | 分开看 LiveTalking 输出 fps、浏览器页面 fps、网络带宽。 |

日志关键词：

```text
LiveTalking: packed alpha webrtc, alpha audio input, output metrics
ppt-ctrl: /classroom-overlay, /selkies, /livetalking
browser: WebRTC state, ICE state, page fps
```

## 8. 相关文档

| 文档 | 内容 |
| --- | --- |
| [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) | 当前对外接口规范 |
| [PRODUCTION-DEPLOYMENT.md](PRODUCTION-DEPLOYMENT.md) | 首次部署和日常启动 |
| [API-PROTOCOL.md](API-PROTOCOL.md) | LiveTalking 全量接口协议 |
| [SPEAKING-MOTION-CLIPS.md](SPEAKING-MOTION-CLIPS.md) | 多动作 avatar 制作 |
