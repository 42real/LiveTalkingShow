# GZHU PPT 数字人接入现状

本文说明 `LiveTalking` 接入 `gzhu-robot` PPT 展示链路后的实际架构、数据流和接口状态。部署操作见 [PRODUCTION-DEPLOYMENT.md](PRODUCTION-DEPLOYMENT.md)，LiveTalking 接口字段见 [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md)。

## 1. 当前结论

现有实现已经可以完成：

- `ppt-ctrl` 打开、翻页、关闭 PPT。
- `tts-seed` / robottts 兼容 TTS 把 PCM 音频推给 LiveTalking。
- LiveTalking 用真实音频流驱动数字人嘴型和说话/静音状态。
- LiveTalking 输出透明数字人视频。
- 浏览器页面级叠加：`ppt-ctrl /classroom-overlay` 把 Selkies PPT 桌面和 LiveTalking 数字人合成到同一浏览器页面。
- 容器内 overlay 方案：`ppt-ctrl` 容器内可选启动 GTK 透明窗口，把数字人画到 Selkies 捕获的桌面层。

当前推荐演示链路是 **浏览器页面级叠加 + LiveTalking packed WebRTC**：

```text
https://<display-host>:<overlay-https-port>/classroom-overlay?output=webrtc-packed&readonly=1&max_height=720&fps=25&autoconnect=1
```

该链路的优点是远程访问简单、浏览器中可直接看到 PPT + 透明数字人、控制栏可拖动和无级缩放。它不是操作系统级置顶窗口，而是浏览器页面内叠加。

## 2. 原有架构数据流（无数字人）

数字人接入前，`ppt-ctrl` 只负责 PPT 放映控制和远程桌面输出。TTS/机器人发声链路与 PPT 画面没有视频层面的耦合。

```mermaid
flowchart LR
  O[Orchestrator<br/>业务编排]
  P[ppt-ctrl<br/>FastAPI]
  LO[LibreOffice / UNO]
  S[PPT 放映画面]
  SK[Selkies<br/>远程桌面]
  R[浏览器 / 投屏端]
  T[tts-seed / robot-tts<br/>TTS 服务]
  A[音频播放端<br/>机器人/浏览器/系统声卡]

  O -- "REST<br/>/open /next /prev /goto /close" --> P
  P -- "UNO 控制" --> LO
  LO -- "放映窗口" --> S
  S -- "桌面捕获" --> SK
  SK -- "HTTPS/WebRTC 或 WebSocket 桌面" --> R

  O -- "REST<br/>/tts/task/start" --> T
  T -- "音频输出" --> A
```

原有接口边界：

| 模块 | 主要职责 | 已有接口 |
| --- | --- | --- |
| orchestrator | 统一编排 PPT 和 TTS | 调用下游服务 |
| ppt-ctrl | PPT 打开、翻页、跳转、关闭、状态查询 | `POST /open`、`/next`、`/prev`、`/goto`、`/close`、`GET /status` |
| LibreOffice / UNO | 实际放映 PPT | 本地 UNO，不直接暴露给外部 |
| Selkies | 输出远程桌面 | 浏览器访问 `https://<host>:<PPT_GUI_PORT>/` |
| TTS | 文本转音频 | `/tts/task/start` |

## 3. 当前架构数据流（有数字人）

当前数字人接入新增了三件事：

- LiveTalking 接收 TTS 推来的 PCM 音频，生成嘴型和透明视频帧。
- 显示端把数字人视频叠到 PPT 画面上。
- TTS 不再只负责“播放声音”，还要把音频流送到 LiveTalking。

### 3.1 推荐链路：浏览器页面级叠加

```mermaid
flowchart LR
  O[Orchestrator<br/>业务编排]
  T[tts-seed / robot-tts<br/>TTS 服务]
  L[LiveTalking<br/>音频驱动数字人]
  B[浏览器 / 投屏端<br/>classroom-overlay 页面]

  subgraph PCT[ppt-ctrl 服务]
    P[ppt-ctrl<br/>FastAPI]
    CP[/classroom-overlay<br/>页面级叠加页]
    SP[/selkies 代理]
    LP[/livetalking 代理]
  end

  subgraph Desk[ppt-ctrl 桌面容器]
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

浏览器页面内部合成：

```text
Selkies iframe 显示 PPT 桌面
+ LiveTalking packed WebRTC 视频轨
  - 左半：color
  - 右半：alpha
+ WebGL 合成透明数字人 canvas
+ 控制栏：连接、静音、按钮缩放、滑块缩放、日志
```

常用访问：

```text
https://<host>:8128/classroom-overlay?output=webrtc-packed&readonly=1&max_height=720&fps=25&autoconnect=1
```

`readonly=1` 时，Selkies iframe 不接收鼠标，前台只操作数字人控制栏。PPT 翻页由 orchestrator 或 curl 调 `ppt-ctrl` API 完成。

### 3.2 可选链路：容器内 GTK overlay

```mermaid
flowchart LR
  O[Orchestrator]
  T[TTS 服务]
  L[LiveTalking]
  R[浏览器 / 投屏端]

  subgraph D[ppt-ctrl 桌面容器]
    P[ppt-ctrl FastAPI]
    LO[LibreOffice / UNO]
    S[PPT 放映画面]
    V[GTK Overlay<br/>透明数字人窗口]
    X[Wayland 桌面合成层]
    SK[Selkies]
  end

  O -- "REST<br/>PPT 控制" --> P
  P -- "UNO" --> LO
  LO --> S
  O -- "REST<br/>/tts/task/start" --> T
  T -- "WebSocket<br/>/alpha/input/audio" --> L
  V -- "WebSocket<br/>/alpha/ws?format=rgba" --> L
  V -- "可选 WebSocket<br/>/alpha/audio" --> L
  S --> X
  V --> X
  X --> SK
  SK -- "远程桌面" --> R
```

该方案适合把数字人作为桌面的一部分由 Selkies 捕获。它依赖 Wayland / gtk-layer-shell，位置和大小通过 `DIGITAL_HUMAN_*` 环境变量控制。

## 4. 现有接口实现状态

### 4.1 LiveTalking

| 接口 | 状态 | 用途 |
| --- | --- | --- |
| `POST /alpha/session` | 已实现 | 创建或复用数字人 session。 |
| `GET /alpha/input/audio` WebSocket | 已实现 | 生产主输入，TTS 推 PCM 音频流。 |
| `POST /alpha/webrtc/packed_offer` | 已实现 | 远程透明显示主输出，单 WebRTC 视频轨携带 color+alpha，并带 audio track。 |
| `GET /alpha/ws` WebSocket | 已实现 | 本机/容器 overlay 输出 RGBA/BGRA 透明帧。 |
| `GET /alpha/audio` WebSocket | 已实现 | 输出 LiveTalking 侧 PCM 音频，供 overlay/Web 播放。 |
| `POST /alpha/speak` | 已实现 | 调试接口，LiveTalking 自己调用 TTS。生产更推荐 TTS 直接推 `/alpha/input/audio`。 |
| `GET/POST /alpha/mouth_motion` | 已实现 | 伪音频动嘴，仅用于演示和无真实音频场景。 |
| `GET /api/admin/sessions` | 已实现 | 查询 session 状态、音频状态和动作状态。 |
| `POST /interrupt_talk` | 已实现 | 中断当前说话。 |

### 4.2 ppt-ctrl

| 接口 | 状态 | 用途 |
| --- | --- | --- |
| `GET /health` | 已实现 | 服务存活检查。 |
| `GET /status` | 已实现 | PPT 当前状态。 |
| `POST /open` | 已实现 | 打开课件，并尝试进入 LibreOffice slideshow。 |
| `POST /close` | 已实现 | 关闭课件。 |
| `POST /next` / `POST /prev` | 已实现 | 翻页。 |
| `POST /goto` | 已实现 | 跳转页码，字段是 `slide`，从 0 开始。 |
| `GET /classroom-overlay` | 已实现于当前分支 | 浏览器页面级叠加入口。 |
| `/selkies`、`/selkies/{path}`、`WS /selkies/websockets` | 已实现于当前分支 | 代理 Selkies 桌面给 `/classroom-overlay`。 |
| `/livetalking`、`/livetalking/{path}`、`WS /livetalking/{path}` | 已实现于当前分支 | 代理 LiveTalking HTTP/WebSocket，避免浏览器跨域和混合协议问题。 |
| `POST /digital-human/show` | 未实现 | 之前文档里的规划接口。当前不是实际接口。 |
| `POST /digital-human/hide` | 未实现 | 之前文档里的规划接口。 |
| `POST /digital-human/layout` | 未实现 | 之前文档里的规划接口。 |
| `GET /digital-human/status` | 未实现 | 之前文档里的规划接口。 |

### 4.3 TTS

| 接口 | 状态 | 用途 |
| --- | --- | --- |
| `POST /tts/task/start` | 在 tts-seed / robottts 兼容服务中实现 | 文本合成音频，并把 `target_hardware` 指向 LiveTalking `/alpha/input/audio`。 |

TTS task 示例：

```json
{
  "task_id": "slide-001",
  "text": "现在讲解第一页内容。",
  "voice_id": 0,
  "mode": "instruct2",
  "prompts": "请自然清晰地讲解。",
  "target_hardware": "ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1"
}
```

## 5. 当前如何对接

### 5.1 PPT 控制

```bash
PPT_API=http://<ppt-host>:8010

curl -X POST "$PPT_API/open" \
  -H 'Content-Type: application/json' \
  -d '{"path":"/workspace/runtime/course/demo.pptx"}'

curl -X POST "$PPT_API/next"
curl -X POST "$PPT_API/prev"
curl -X POST "$PPT_API/goto" \
  -H 'Content-Type: application/json' \
  -d '{"slide":3}'
curl -X POST "$PPT_API/close"
```

### 5.2 音频驱动数字人

```text
ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

WebSocket 消息：

```text
TEXT   {"type":"start","task_id":"...","sample_rate":16000,"channels":1,"sample_width":2}
BINARY PCM16 mono 16kHz chunk
BINARY PCM16 mono 16kHz chunk
TEXT   {"type":"end","task_id":"...","reason":"completed"}
```

推荐音频参数：

| 项 | 推荐值 |
| --- | --- |
| 编码 | PCM little-endian |
| 采样率 | `16000 Hz` |
| 声道 | mono |
| 位深 | signed 16-bit |
| chunk | `20-80ms`，常用 `40ms` |

### 5.3 显示数字人

浏览器页面级叠加：

```text
https://<overlay-host>:<overlay-https-port>/classroom-overlay?output=webrtc-packed&readonly=1&max_height=720&fps=25&autoconnect=1
```

容器内 overlay：

```env
DIGITAL_HUMAN_ENABLE=1
DIGITAL_HUMAN_LIVETALKING_URL=http://host.docker.internal:8050
DIGITAL_HUMAN_FPS=25
DIGITAL_HUMAN_MAX_HEIGHT=720
DIGITAL_HUMAN_X=1120
DIGITAL_HUMAN_Y=120
DIGITAL_HUMAN_WIDTH=420
DIGITAL_HUMAN_HEIGHT=720
DIGITAL_HUMAN_SCALE=1
DIGITAL_HUMAN_FIT=contain
DIGITAL_HUMAN_CONTROL_BAR=1
DIGITAL_HUMAN_CONTROL_AUTO_HIDE_SECONDS=4
DIGITAL_HUMAN_WAYLAND_DISPLAY=wayland-0
```

## 6. 对外接口是否需要更新

代码层面，当前推荐链路不需要新增接口即可跑通：

- PPT 控制继续使用 `ppt-ctrl` 现有 `/open`、`/next`、`/goto`、`/close`。
- 音频驱动使用 LiveTalking `/alpha/input/audio`。
- 远程透明显示使用 LiveTalking `/alpha/webrtc/packed_offer`，由 `ppt-ctrl /classroom-overlay` 页面代理访问。

文档层面已经同步：[DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) 中将 `POST /digital-human/show`、`/hide`、`/layout`、`/status` 标注为规划接口。当前 ppt-ctrl 代码没有这些路由，不能作为实际调用入口。

如果后续希望 orchestrator 统一控制数字人显示生命周期，而不是让用户手动打开 `/classroom-overlay` 页面，则需要新增 ppt-ctrl 对外接口：

| 建议接口 | 作用 |
| --- | --- |
| `POST /digital-human/show` | 创建/显示浏览器级叠加页或容器 overlay。 |
| `POST /digital-human/hide` | 隐藏或停止 overlay。 |
| `POST /digital-human/layout` | 设置数字人位置、大小、缩放、输出模式。 |
| `GET /digital-human/status` | 查询显示端连接状态、布局、当前 LiveTalking 地址。 |

这四个接口目前不是现有实现的一部分。

## 7. 排障重点

| 现象 | 优先检查 |
| --- | --- |
| 页面显示 connected 但没有数字人 | LiveTalking `alpha-render` 是否报错；`/alpha/ws` 是否有非空 alpha 帧；浏览器是否刷新到最新 `/classroom-overlay`。 |
| 浏览器页面打不开或 Selkies 报 secure connection | 局域网访问 `/classroom-overlay` 需要 HTTPS。 |
| PPT 背景不显示 | `/selkies/` 代理是否正常，Selkies 容器是否运行。 |
| 数字人黑屏 | LiveTalking 是否开启 `LIVETALKING_ALPHA_OUTPUT=1`，`/alpha/webrtc/packed_offer` 是否成功。 |
| 说话状态抖动 | TTS 音频是否太短或间隔太大，建议持续推 20-80ms PCM chunk。 |
| 音频重复 | 只保留一个播放端：TTS 端、浏览器 WebRTC audio track、或 `/alpha/audio` overlay 播放三选一。 |
| FPS 不稳 | 分别看 LiveTalking `video_fps`、packed WebRTC 日志、浏览器端显示 FPS。 |

日志关键词：

```text
LiveTalking: packed alpha webrtc, output metrics, avatar process metrics, alpha audio input
ppt-ctrl: /classroom-overlay, /selkies, /livetalking, WebSocket proxy
overlay: recv_fps, draw_fps, last_error
```

## 8. 相关文档

| 文档 | 内容 |
| --- | --- |
| [PRODUCTION-DEPLOYMENT.md](PRODUCTION-DEPLOYMENT.md) | 首次部署和日常启动主手册 |
| [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) | 对外接口字段和实现状态 |
| [API-PROTOCOL.md](API-PROTOCOL.md) | LiveTalking 全量接口协议 |
| [SPEAKING-MOTION-CLIPS.md](SPEAKING-MOTION-CLIPS.md) | 多动作 avatar 制作 |
| `gzhu-robot/src/ppt-ctrl/docs/container-mode.md` | ppt-ctrl 容器模式、浏览器叠加页和 overlay 配置 |
