# 生产部署与日常启动

本文是 LiveTalking 接入 PPT 展示的主操作手册。当前生产显示只保留 **浏览器叠加页**：`ppt-ctrl /classroom-overlay` 在同一浏览器页面内显示 Selkies PPT 桌面和 LiveTalking 透明数字人。

```text
TTS / tts-seed / robot-tts
  -> WebSocket 推 PCM 到 LiveTalking /alpha/input/audio
LiveTalking
  -> packed WebRTC 输出透明数字人音视频 /alpha/webrtc/packed_offer
ppt-ctrl
  -> /classroom-overlay 页面代理 /selkies 和 /livetalking
浏览器 / 投屏端
  -> 显示 PPT + 透明数字人
```

配置优先级：

```text
ENV > .env > config.yaml
```

## 1. 服务分工

| 服务 | 默认端口 | 作用 |
| --- | --- | --- |
| LiveTalking | `8050` | 加载 avatar，接收 PCM 音频流，输出 packed WebRTC 数字人音视频。 |
| TTS / tts-seed | `8036` 或实际部署端口 | 合成语音，并把 PCM 推给 LiveTalking。 |
| ppt-ctrl API | `8010` | 打开、翻页、关闭 PPT，并提供 `/classroom-overlay` 页面。 |
| Selkies 桌面 | `3100` 或实际部署端口 | 提供 PPT 桌面画面，由 `/classroom-overlay` 代理显示。 |

生产数据流：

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

  subgraph Desk[ppt-ctrl 桌面容器]
    LO[LibreOffice / UNO]
    S[PPT 放映画面]
    SK[Selkies<br/>远程桌面]
  end

  O -- "REST<br/>/open /next /goto /close" --> P
  P -- "UNO 控制" --> LO
  LO --> S
  S --> SK

  O -- "REST<br/>/tts/task/start" --> T
  T -- "WebSocket<br/>PCM16 mono 16kHz<br/>/alpha/input/audio" --> L

  B -- "GET<br/>/classroom-overlay" --> CP
  CP -- "iframe<br/>/selkies/" --> SP
  SP -- "HTTPS/WebSocket<br/>桌面代理" --> SK
  CP -- "POST<br/>/livetalking/alpha/webrtc/packed_offer" --> LP
  LP -- "POST<br/>/alpha/webrtc/packed_offer" --> L
  L -- "WebRTC<br/>packed video + audio track" --> B
```

## 2. 首次部署

### 2.1 准备 LiveTalking

```bash
cd /path/to/LiveTalking
uv sync --python 3.10 --inexact
cp .env.example .env
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip-demo
```

已有自定义 avatar 时，把目录放到：

```text
data/avatars/<avatar_id>/
```

然后在 `.env` 设置：

```env
LIVETALKING_MODEL=wav2lip
AVATAR_ID=<avatar_id>
LIVETALKING_ALPHA_OUTPUT=1
LIVETALKING_PORT=8050
```

### 2.2 启动 LiveTalking

```bash
cd /path/to/LiveTalking
HF_ENDPOINT=https://hf-mirror.com ./entrypoint.sh
```

检查：

```bash
curl http://127.0.0.1:8050/api/admin/config
curl -X POST http://127.0.0.1:8050/alpha/session \
  -H 'Content-Type: application/json' \
  -d '{"reuse":true}'
```

### 2.3 启动 TTS

生产使用真实 `robot-tts`、`tts-seed` 或同协议服务。测试时可用仓库自带 TTS：

```bash
cd /path/to/LiveTalking/testclient
cp .env.example .env
TEST_TTS_PROVIDER=edge ./start-tts.sh
```

检查：

```bash
curl http://127.0.0.1:8036/health
curl http://127.0.0.1:8036/tts/voices
```

### 2.4 启动 ppt-ctrl

`ppt-ctrl` 来自 `gzhu-robot/src/ppt-ctrl`。它负责 PPT 控制、Selkies 桌面代理和 `/classroom-overlay` 浏览器叠加页。

关键配置：

```env
PPT_PORT=8010
PPT_GUI_PORT=3100
SELKIES_PROXY_URL=https://127.0.0.1:3100
SELKIES_PROXY_VERIFY_TLS=0
LIVETALKING_PROXY_URL=http://127.0.0.1:8050
LIVETALKING_PROXY_VERIFY_TLS=0
```

容器化部署按 `gzhu-robot` 的 `edge-ppt` 流程启动；宿主机模式按 `gzhu-robot/src/ppt-ctrl/README.md` 启动。

检查：

```bash
curl http://127.0.0.1:8010/health
curl http://127.0.0.1:8010/status
```

## 3. 打开 PPT 和显示数字人

PPT 路径必须是 `ppt-ctrl` 所在环境能访问的路径。容器模式一般是：

```bash
curl -X POST http://127.0.0.1:8010/open \
  -H 'Content-Type: application/json' \
  -d '{"path":"/workspace/runtime/course/人工智能通识课-v1-0512.pptx"}'
```

浏览器打开叠加页：

```text
https://<ppt-ctrl-host>:<ppt-https-port>/classroom-overlay?readonly=1&max_height=720&fps=25&autoconnect=1
```

常用参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `readonly` | `1` | `1` 时底层 Selkies iframe 不接收鼠标，前台只操作数字人。 |
| `max_height` | `720` | 请求 LiveTalking 输出最大高度。 |
| `max_width` | `0` | 请求 LiveTalking 输出最大宽度，`0` 表示不限制。 |
| `fps` | `25` | 请求输出帧率。 |
| `x/y` | 页面默认 | 数字人初始位置。 |
| `width/height` | `405/720` | 初始显示尺寸，连接后按真实帧比例缩放。 |
| `autoconnect` | `0` | `1` 表示页面加载后自动连接数字人。 |

局域网访问建议使用 HTTPS。Selkies 前端要求安全上下文，HTTP 访问可能提示 secure connection 错误。

## 4. 推送音频驱动

TTS task 的 `target_hardware` 指向 LiveTalking 音频输入：

```bash
curl -X POST http://127.0.0.1:8036/tts/task/start \
  -H 'Content-Type: application/json' \
  -d '{
    "task_id": "demo-001",
    "text": "你好，现在由外部 TTS 音频流驱动数字人讲话。",
    "voice_id": 0,
    "mode": "instruct2",
    "prompts": "请自然清晰地朗读。",
    "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?interrupt=1"
  }'
```

音频输入协议：

```text
TEXT   {"type":"start","task_id":"...","sample_rate":16000,"channels":1,"sample_width":2}
BINARY PCM16 mono 16kHz chunk
BINARY PCM16 mono 16kHz chunk
TEXT   {"type":"end","task_id":"...","reason":"completed"}
```

推荐 chunk 为 `20-80ms`，常用 `40ms`。音频太短或间隔不稳定，会导致嘴部和 speaking/idle 状态抖动。

## 5. 日常启动顺序

1. 启动 TTS。
2. 启动 LiveTalking。
3. 启动或确认 ppt-ctrl / Selkies 可访问。
4. 打开 PPT。
5. 浏览器打开 `/classroom-overlay`。
6. 调 TTS task，把音频推到 LiveTalking。

## 6. 排障

| 现象 | 检查 |
| --- | --- |
| 叠加页打不开 | ppt-ctrl 是否启动；局域网访问是否使用 HTTPS。 |
| PPT 背景不显示 | `SELKIES_PROXY_URL` 是否正确；直接访问 Selkies 是否能看到桌面。 |
| 数字人黑屏 | LiveTalking 是否启动，`LIVETALKING_ALPHA_OUTPUT=1`，`/alpha/webrtc/packed_offer` 是否返回 answer。 |
| 页面显示 connected 但无画面 | 刷新页面；检查 LiveTalking `alpha-render`、packed WebRTC 日志。 |
| 没声音或声音重复 | 浏览器 WebRTC audio track、TTS 本地播放、机器人播放端只保留一个。 |
| 说话抖动 | TTS 推流是否连续稳定，避免短音频反复 start/end。 |
| FPS 不稳 | 先看 LiveTalking 输出 fps，再看浏览器叠加页显示 fps，区分推理瓶颈和浏览器渲染/网络瓶颈。 |

## 7. 文档入口

| 文档 | 什么时候看 |
| --- | --- |
| [README-LOCAL.md](../README-LOCAL.md) | 本地研发、模型制作、测试客户端入口。 |
| [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) | 外部模块接入接口。 |
| [GZHU-PPT-CTRL-INTEGRATION.md](GZHU-PPT-CTRL-INTEGRATION.md) | PPT 场景的数据流和接口状态。 |
| [SPEAKING-MOTION-CLIPS.md](SPEAKING-MOTION-CLIPS.md) | 制作多动作 avatar。 |
| `gzhu-robot/src/ppt-ctrl/docs/container-mode.md` | ppt-ctrl 容器自身配置和排障。 |
