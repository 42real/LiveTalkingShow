# GZHU PPT 数字人接入现状

本文说明当前 `LiveTalking` 接入 `gzhu-robot` PPT 展示链路后的实际架构、数据流，以及各模块对外暴露的接口。接口字段、请求体和响应体见 [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md)。

当前显示方式：**浏览器页面级叠加**。

```text
浏览器打开 ppt-ctrl /classroom-overlay
  -> 页面显示 Selkies PPT 桌面
  -> 页面连接 LiveTalking packed WebRTC
  -> 浏览器 WebGL 合成透明数字人
```

容器内 GTK overlay、Electron 桌面 overlay、本机 alpha WebSocket 窗口方案不属于当前生产显示链路。

## 1. 原有架构数据流

数字人接入前，PPT 控制和 TTS 输出是两条独立链路。

```mermaid
flowchart LR
  O["Orchestrator<br/>业务编排"]
  P["ppt-ctrl<br/>FastAPI"]
  LO["LibreOffice / UNO"]
  S["PPT 放映画面"]
  SK["Selkies<br/>远程桌面"]
  B["浏览器 / 投屏端"]
  T["tts-seed / robot-tts<br/>TTS 服务"]
  A["音频播放端<br/>机器人/浏览器/系统声卡"]

  O -- "REST<br/>PPT 控制接口" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映窗口" --> S
  S -- "桌面捕获" --> SK
  SK -- "远程桌面" --> B

  O -- "REST<br/>TTS 任务接口" --> T
  T -- "音频输出" --> A
```

原有对外接口：

| 模块 | 对外接口 | 说明 |
| --- | --- | --- |
| ppt-ctrl | `POST /open`、`/next`、`/prev`、`/goto`、`/close`、`GET /status` | PPT 打开、翻页、跳转、关闭和状态查询。 |
| TTS | `POST /tts/task/start` | 文本转语音。 |
| Selkies | 浏览器访问 Selkies 地址 | 输出 PPT 所在图形桌面。 |

## 2. 当前架构数据流

数字人接入后，新增 LiveTalking 和 ppt-ctrl 浏览器叠加页。TTS 音频会推给 LiveTalking，用于驱动嘴型和 speaking/idle 状态。

```mermaid
flowchart LR
  O["Orchestrator<br/>业务编排"]
  T["tts-seed / robot-tts<br/>TTS 服务"]
  L["LiveTalking<br/>数字人推理服务"]
  B["浏览器 / 投屏端"]

  subgraph PCT["ppt-ctrl 服务"]
    P["ppt-ctrl<br/>FastAPI"]
    CP["/classroom-overlay<br/>浏览器叠加页"]
    SP["/selkies/*<br/>Selkies 代理"]
    LP["/livetalking/*<br/>LiveTalking 代理"]
  end

  subgraph Desk["ppt-ctrl 图形环境"]
    LO["LibreOffice / UNO"]
    S["PPT 放映画面"]
    SK["Selkies<br/>远程桌面"]
  end

  O -- "REST<br/>PPT 控制接口" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映窗口" --> S
  S --> SK

  O -- "REST<br/>/tts/task/start<br/>target_hardware" --> T
  T -- "WebSocket<br/>/alpha/input/audio<br/>PCM16 mono 16kHz" --> L

  B -- "GET<br/>/classroom-overlay" --> CP
  CP -- "HTTP/WS<br/>/selkies/*" --> SP
  SP -- "代理" --> SK
  CP -- "POST<br/>/livetalking/alpha/webrtc/packed_offer" --> LP
  LP -- "代理<br/>/alpha/webrtc/packed_offer" --> L
  L -- "WebRTC<br/>packed color+alpha + audio" --> B
```

浏览器页面显示内容：

```text
Selkies iframe：PPT 桌面
LiveTalking WebRTC：packed color+alpha 数字人视频 + audio track
WebGL/canvas：透明合成后的数字人
控制栏：连接、静音、缩放、日志
```

## 3. 当前各模块对外接口

### 3.1 LiveTalking

| 方法 | 路径 | 状态 | 用途 |
| --- | --- | --- | --- |
| `GET` | `/alpha/input/audio` | 已实现 | WebSocket，接收 TTS 推来的 PCM 音频。 |
| `POST` | `/alpha/webrtc/packed_offer` | 已实现 | 返回 packed color+alpha WebRTC answer。 |
| `POST` | `/alpha/session` | 已实现 | 创建或复用数字人 session。 |
| `POST` | `/alpha/close` | 已实现 | 关闭数字人 session。 |
| `POST` | `/interrupt_talk` | 已实现 | 中断当前说话队列。 |
| `GET` | `/api/admin/sessions` | 已实现 | 查询 session、说话状态、动作缓存。 |
| `GET` | `/api/admin/config` | 已实现 | 查询 LiveTalking 启动配置。 |
| `GET` | `/motion/clips` | 已实现 | 查询 speaking/idle 动作素材。 |
| `POST` | `/motion/select` | 已实现 | 切换 speaking/idle 动作素材。 |
| `GET/POST` | `/alpha/mouth_motion` | 已实现 | 伪音频动嘴联调。 |
| `POST` | `/alpha/speak` | 已实现 | 文本朗读联调。 |

当前生产链路核心接口：

```text
GET  /alpha/input/audio
POST /alpha/webrtc/packed_offer
```

### 3.2 ppt-ctrl

| 方法 | 路径 | 状态 | 用途 |
| --- | --- | --- | --- |
| `GET` | `/health` | 已实现 | 服务存活检查。 |
| `GET` | `/status` | 已实现 | 查询 PPT 状态。 |
| `POST` | `/open` | 已实现 | 打开 PPT 并进入放映。 |
| `POST` | `/close` | 已实现 | 关闭 PPT。 |
| `POST` | `/next` | 已实现 | 下一页。 |
| `POST` | `/prev` | 已实现 | 上一页。 |
| `POST` | `/goto` | 已实现 | 跳转到指定页。 |
| `GET` | `/classroom-overlay` | 已实现 | 浏览器叠加页入口。 |
| `GET/POST/...` | `/selkies`、`/selkies/{path}` | 已实现 | Selkies HTTP 代理。 |
| `WS` | `/selkies/websockets` | 已实现 | Selkies WebSocket 代理。 |
| `GET/POST/...` | `/livetalking`、`/livetalking/{path}` | 已实现 | LiveTalking HTTP 代理。 |
| `WS` | `/livetalking/{path}` | 已实现 | LiveTalking WebSocket 代理。 |
| `POST` | `/insert` | 已实现 | 插入图片。 |
| `POST` | `/insert-base64` | 已实现 | 插入 base64 图片。 |
| `POST` | `/insert-text` | 已实现 | 插入文本页。 |
| `POST` | `/subtitle/show` | 已实现 | 显示字幕。 |
| `POST` | `/subtitle/clear` | 已实现 | 清除字幕。 |
| `GET` | `/subtitle/status` | 已实现 | 查询字幕状态。 |

当前数字人显示链路核心接口：

```text
GET /classroom-overlay
GET/POST/WS /selkies/*
GET/POST/WS /livetalking/*
```

### 3.3 TTS / tts-seed / robot-tts

| 方法 | 路径 | 状态 | 用途 |
| --- | --- | --- | --- |
| `POST` | `/tts/task/start` | 已实现或需兼容 | 发起 TTS 任务，并将音频推到 `target_hardware`。 |

当前要求：

```text
target_hardware = ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
音频格式 = PCM16 mono 16kHz
```

## 4. 待实现的 ppt-ctrl 数字人接口

当前 `ppt-ctrl` 只暴露 `/classroom-overlay` 作为显示入口，还没有统一的数字人控制 API。后续升级后，建议由 `ppt-ctrl` 暴露以下接口，统一管理显示状态、布局、LiveTalking session 和音频输入地址。

| 方法 | 路径 | 状态 | 用途 |
| --- | --- | --- | --- |
| `POST` | `/digital-human/show` | 待实现 | 显示数字人，创建或复用 session，返回叠加页地址和音频输入地址。 |
| `POST` | `/digital-human/hide` | 待实现 | 隐藏数字人。 |
| `POST` | `/digital-human/layout` | 待实现 | 设置数字人的位置、尺寸、缩放和播放选项。 |
| `GET` | `/digital-human/status` | 待实现 | 查询数字人显示状态、布局、浏览器连接状态。 |

待实现版本架构数据流：

```mermaid
flowchart LR
  O["Orchestrator<br/>业务编排"]
  P["ppt-ctrl<br/>PPT 控制 + 数字人显示控制"]
  T["tts-seed / robot-tts<br/>TTS 服务"]
  L["LiveTalking<br/>数字人推理服务"]
  B["浏览器 / 投屏端<br/>classroom-overlay"]
  SK["Selkies<br/>PPT 桌面输出"]
  LO["LibreOffice / UNO<br/>PPT 放映"]

  O -- "REST<br/>PPT 控制接口" --> P
  O -- "REST<br/>/digital-human/show / layout / hide / status" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映画面" --> SK
  B -- "GET<br/>overlay_url" --> P
  B -- "页面内加载<br/>/selkies/*" --> P
  P -- "代理" --> SK

  P -- "内部调用<br/>/alpha/session" --> L
  P -- "返回<br/>overlay_url + audio_input_ws" --> O
  O -- "REST<br/>/tts/task/start<br/>target_hardware=audio_input_ws" --> T
  T -- "WebSocket<br/>PCM16 mono 16kHz<br/>/alpha/input/audio" --> L
  B -- "页面内连接<br/>/livetalking/alpha/webrtc/packed_offer" --> P
  P -- "代理<br/>/alpha/webrtc/packed_offer" --> L
  L -- "WebRTC<br/>packed color+alpha + audio" --> B
```

目标调用关系说明：

`/digital-human/show` 的核心作用不是直接播放声音或生成画面，而是让 `ppt-ctrl` 准备好数字人显示会话，并返回两个后续要用的地址：

| 返回字段 | 给谁用 | 用途 |
| --- | --- | --- |
| `overlay_url` | 浏览器 / 投屏端 | 打开 PPT + 数字人叠加页。 |
| `audio_input_ws` | Orchestrator 转交给 TTS | TTS 把 PCM 音频推到这个 WebSocket，驱动数字人说话。 |

时序如下：

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant P as ppt-ctrl
  participant B as 浏览器/投屏端
  participant T as TTS
  participant L as LiveTalking

  O->>P: POST /digital-human/show
  P->>L: POST /alpha/session 创建或复用 session
  L-->>P: sessionid
  P-->>O: overlay_url + audio_input_ws + sessionid

  B->>P: GET overlay_url
  P-->>B: /classroom-overlay 页面
  B->>P: POST /livetalking/alpha/webrtc/packed_offer
  P->>L: POST /alpha/webrtc/packed_offer
  L-->>B: WebRTC packed color+alpha + audio

  O->>T: POST /tts/task/start target_hardware=audio_input_ws
  T->>L: WebSocket /alpha/input/audio PCM16 mono 16kHz
  L-->>B: 数字人画面和 audio track 更新
```

这个边界下，Orchestrator 只调用 ppt-ctrl 和 TTS；LiveTalking session 由 ppt-ctrl 管理。

## 5. 当前启动和调用

### 5.1 启动 LiveTalking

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

### 5.2 启动 ppt-ctrl / Selkies

关键配置：

```env
PPT_PORT=8010
SELKIES_PROXY_URL=https://127.0.0.1:3100
SELKIES_PROXY_VERIFY_TLS=0
LIVETALKING_PROXY_URL=http://127.0.0.1:8050
LIVETALKING_PROXY_VERIFY_TLS=0
```

检查：

```bash
curl http://127.0.0.1:8010/health
curl http://127.0.0.1:8010/status
```

### 5.3 打开 PPT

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

### 5.4 打开浏览器叠加页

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

局域网访问通常要使用 HTTPS。

### 5.5 推送音频驱动数字人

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

## 6. 排障入口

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

## 7. 相关文档

| 文档 | 内容 |
| --- | --- |
| [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) | 各模块对外接口规范 |
| [PRODUCTION-DEPLOYMENT.md](PRODUCTION-DEPLOYMENT.md) | 首次部署和日常启动 |
| [API-PROTOCOL.md](API-PROTOCOL.md) | LiveTalking 全量接口协议 |
| [SPEAKING-MOTION-CLIPS.md](SPEAKING-MOTION-CLIPS.md) | 多动作 avatar 制作 |
