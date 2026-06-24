# 生产部署与日常启动

本文是 LiveTalking 数字人接入 PPT 远程桌面的主操作手册。首次部署、日常启动、端口修改、音频驱动和显示排障都先看这里。

适用目标：

```text
外部 TTS/tts-seed 输出 PCM 音频流
  -> LiveTalking 生成透明数字人画面
  -> ppt-ctrl 桌面容器内 overlay 显示到 PPT 上方
  -> Selkies 远程桌面给投屏端或浏览器观看
```

配置优先级：

```text
ENV > .env > config.yaml
```

## 1. 服务分工

| 服务 | 默认端口 | 作用 | 主要配置位置 |
| --- | --- | --- | --- |
| LiveTalking | `8050` | 加载 avatar，接收音频流，输出透明视频帧 | `LiveTalking/.env`、`config.yaml` |
| TTS/tts-seed | `8036` 或实际部署端口 | 合成语音，并把 PCM 推给 LiveTalking | TTS 服务自身配置 |
| ppt-ctrl API | `8010` | 打开、翻页、关闭 PPT | `gzhu-robot/deploy/edge-ppt.env` |
| Selkies 桌面 | `3100` | 浏览器/投屏端看到 PPT + 数字人 | `gzhu-robot/deploy/edge-ppt.env` |
| overlay | 容器内进程 | 在 PPT 上方绘制透明数字人 | `DIGITAL_HUMAN_*` 环境变量 |

生产推荐数据流：

```mermaid
flowchart LR
  O[Orchestrator<br/>业务编排]
  T[tts-seed / robot-tts<br/>TTS 服务]
  L[LiveTalking<br/>音频驱动数字人]
  R[浏览器 / 投屏端]

  subgraph D[Desktop Container<br/>ppt-ctrl 镜像 + LibreOffice + Selkies]
    P[ppt-ctrl<br/>FastAPI]
    LO[LibreOffice / UNO]
    S[PPT 放映画面]
    V[Direct Overlay<br/>透明数字人窗口]
    X[Wayland 桌面合成层]
    SK[Selkies<br/>远程桌面]
  end

  O -- "REST<br/>/open /next /goto /close" --> P
  O -- "REST<br/>/tts/task/start" --> T
  T -- "WebSocket<br/>PCM16 mono 16kHz<br/>/alpha/input/audio" --> L
  P -- "UNO" --> LO
  LO -- "放映窗口" --> S
  V -- "WebSocket<br/>/alpha/ws?format=rgba&fps=25&max_height=720" --> L
  L -- "RGBA alpha frames" --> V
  S --> X
  V --> X
  X --> SK
  SK -- "HTTPS 远程桌面" --> R
```

## 2. 首次部署

### 2.1 准备 LiveTalking

```bash
cd /path/to/LiveTalking
uv sync --python 3.10 --inexact
cp .env.example .env
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip-demo
```

`wav2lip-demo` 会准备最小可运行资产：

```text
models/wav2lip.pth
data/avatars/wav2lip_avatar_female_model/
```

如果只部署已有自定义 avatar，把 avatar 目录放到：

```text
data/avatars/<avatar_id>/
```

然后在 `.env` 中设置：

```env
LIVETALKING_MODEL=wav2lip
AVATAR_ID=<avatar_id>
LIVETALKING_ALPHA_OUTPUT=1
LIVETALKING_PORT=8050
```

常用模型资产下载：

| 命令 | 作用 |
| --- | --- |
| `./scripts/download-models.sh wav2lip-demo` | Wav2Lip checkpoint + 默认 avatar |
| `./scripts/download-models.sh wav2lip` | 只下载 `models/wav2lip.pth` |
| `./scripts/download-models.sh s3fd` | 制作 Wav2Lip avatar 所需人脸检测模型 |
| `./scripts/download-models.sh musetalk` | MuseTalk 运行和制作所需模型 |
| `./scripts/download-models.sh all` | 下载全部模型资产 |

### 2.2 配置 TTS 地址

生产环境使用真实 `robot-tts`、`tts-seed` 或同协议服务。LiveTalking 只需要知道 TTS HTTP 地址：

```env
LIVETALKING_TTS=robottts
TTS_SERVER_URL=http://<tts-host>:<tts-port>
ROBOTTTS_MODE=instruct2
```

本地没有真实 TTS 时，可以启动测试 TTS：

```bash
cd /path/to/LiveTalking/testclient
cp .env.example .env
TEST_TTS_PROVIDER=edge ./start-tts.sh
```

百炼测试：

```bash
TEST_TTS_PROVIDER=bailian DASHSCOPE_API_KEY=你的Key ./start-tts.sh
```

检查：

```bash
curl http://127.0.0.1:8036/health
curl http://127.0.0.1:8036/tts/voices
```

### 2.3 启动 LiveTalking

```bash
cd /path/to/LiveTalking
HF_ENDPOINT=https://hf-mirror.com ./entrypoint.sh
```

端口或 avatar 临时覆盖：

```bash
LIVETALKING_PORT=8051 AVATAR_ID=<avatar_id> ./entrypoint.sh
```

健康检查：

```bash
curl http://127.0.0.1:8050/api/admin/config
curl -X POST http://127.0.0.1:8050/alpha/session \
  -H 'Content-Type: application/json' \
  -d '{"reuse":true}'
```

### 2.4 部署 PPT 桌面容器

`ppt-ctrl` 桌面容器来自 `gzhu-robot/src/ppt-ctrl`。它同时承载：

```text
ppt-ctrl API
LibreOffice 放映窗口
Selkies 远程桌面
数字人 overlay
```

进入部署目录：

```bash
cd /path/to/gzhu-robot/deploy
cp edge-ppt.env edge-ppt.local.env
```

编辑 `edge-ppt.local.env`，至少确认：

```env
PPT_PORT=8010
PPT_GUI_PORT=3100

DIGITAL_HUMAN_ENABLE=1
DIGITAL_HUMAN_LIVETALKING_URL=http://host.docker.internal:8050
DIGITAL_HUMAN_FPS=25
DIGITAL_HUMAN_MAX_HEIGHT=720
DIGITAL_HUMAN_X=1120
DIGITAL_HUMAN_Y=120
DIGITAL_HUMAN_WIDTH=420
DIGITAL_HUMAN_HEIGHT=720
DIGITAL_HUMAN_SCALE=1
DIGITAL_HUMAN_CONTROL_AUTO_HIDE_SECONDS=4
DIGITAL_HUMAN_WAYLAND_DISPLAY=wayland-1
```

同一主机只部署一套生产 `ppt-ctrl` 桌面容器时，按上面的端口即可。

已有 `ppt-ctrl` 容器正在服务时，不要用同一个 compose 文件直接另起一套测试服务。该 compose 文件固定了 `container_name: ppt-ctrl`，只改 `PPT_PORT/PPT_GUI_PORT` 仍会撞容器名。临时测试第二套容器时，需要复制 compose 文件并同时修改 `container_name`、端口和持久化目录；生产交接建议只维护一套容器。

如果是首次部署，或在维护窗口内调整现有容器端口，可以修改：

```env
PPT_PORT=8012
PPT_GUI_PORT=3110
```

构建和启动：

```bash
docker compose -f compose.edge-ppt.yml --env-file edge-ppt.local.env build
docker compose -f compose.edge-ppt.yml --env-file edge-ppt.local.env up -d
```

检查：

```bash
curl http://127.0.0.1:8010/health
docker logs ppt-ctrl --tail 120
```

访问远程桌面：

```text
https://<display-host>:<PPT_GUI_PORT>/
```

### 2.5 打开 PPT 并推送一段音频

PPT 路径必须是容器内路径，例如 `/workspace/runtime/course/demo.pptx`：

```bash
curl -X POST http://127.0.0.1:8010/open \
  -H 'Content-Type: application/json' \
  -d '{"path":"/workspace/runtime/course/人工智能通识课-v1-0512.pptx"}'
```

如果使用测试 TTS，把 `target_hardware` 指向 LiveTalking 音频输入：

```bash
curl -X POST http://127.0.0.1:8036/tts/task/start \
  -H 'Content-Type: application/json' \
  -d '{
    "task_id": "demo-001",
    "text": "你好，现在由外部 TTS 音频流驱动数字人讲话。",
    "voice_id": 0,
    "mode": "instruct2",
    "prompts": "请自然清晰地朗读。",
    "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio"
  }'
```

## 3. 日常启动

已经部署过之后，日常只需要按顺序启动三个服务。

1. 启动 TTS：

```bash
cd /path/to/tts-service
./entrypoint.sh
```

没有真实 TTS 时：

```bash
cd /path/to/LiveTalking/testclient
TEST_TTS_PROVIDER=edge ./start-tts.sh
```

2. 启动 LiveTalking：

```bash
cd /path/to/LiveTalking
./entrypoint.sh
```

3. 启动或重启 PPT 桌面容器：

```bash
cd /path/to/gzhu-robot/deploy
docker compose -f compose.edge-ppt.yml --env-file edge-ppt.local.env up -d
```

4. 打开远程桌面：

```text
https://<display-host>:<PPT_GUI_PORT>/
```

5. 打开课件并开始讲解：

```bash
curl -X POST http://127.0.0.1:8010/open \
  -H 'Content-Type: application/json' \
  -d '{"path":"/workspace/runtime/course/人工智能通识课-v1-0512.pptx"}'
```

如果修改了 `PPT_PORT`，把上面命令中的 `8010` 替换为实际端口。

## 4. 关键配置

### 4.1 LiveTalking `.env`

| 变量 | 推荐值 | 说明 |
| --- | --- | --- |
| `LIVETALKING_HOST` | `0.0.0.0` | 允许容器或局域网访问 |
| `LIVETALKING_PORT` | `8050` | LiveTalking HTTP/WebSocket 端口 |
| `LIVETALKING_MODEL` | `wav2lip` | 当前主链路推荐 Wav2Lip |
| `AVATAR_ID` | 自定义目录名 | `data/avatars/<AVATAR_ID>` |
| `LIVETALKING_BATCH_SIZE` | `4` | 常用 `1-8`，越小交互等待越短 |
| `LIVETALKING_ALPHA_OUTPUT` | `1` | 必须开启，提供透明视频和音频输入接口 |
| `LIVETALKING_TTS` | `robottts` | 统一接 robottts/tts-seed 兼容 TTS |
| `TTS_SERVER_URL` | `http://<tts-host>:<port>` | LiveTalking 内部文本朗读时调用 |

### 4.2 动作池和缓存

多动作 avatar 使用 `data/avatars/<avatar_id>/motion.json`。没有 `motion.json` 时按旧版单循环 avatar 运行。

推荐先使用 PNG 资产和动作缓存，不默认启用 memmap：

```env
LIVETALKING_PACKED_AVATAR=0
LIVETALKING_PACKED_MOTION=0
LIVETALKING_MOTION_CACHE_CLIPS=12
LIVETALKING_MOTION_PRELOAD=1
LIVETALKING_MOTION_PRELOAD_CLIPS=12
LIVETALKING_MOTION_PREFETCH=1
```

取舍：

| 项 | 效果 |
| --- | --- |
| 缓存/预加载动作 | 切换更稳，内存占用增加 |
| packed `.npy` | 减少 PNG 解码，磁盘体积明显变大 |
| memmap | 启动快、内存低，但访问时仍有磁盘页读取 |
| ram | 播放最稳，启动和内存占用最高 |

### 4.3 overlay 位置和大小

在 `edge-ppt.local.env` 中修改：

| 变量 | 说明 |
| --- | --- |
| `DIGITAL_HUMAN_X/Y` | 数字人左上角位置 |
| `DIGITAL_HUMAN_WIDTH/HEIGHT` | 显示区域大小 |
| `DIGITAL_HUMAN_SCALE` | 显示倍率，只影响窗口显示，不改变推理质量 |
| `DIGITAL_HUMAN_MAX_HEIGHT` | LiveTalking 输出最大高度，影响传输和绘制压力 |
| `DIGITAL_HUMAN_FIT` | `contain` 保持比例，`stretch` 强制拉伸 |
| `DIGITAL_HUMAN_CONTROL_AUTO_HIDE_SECONDS` | 控制条自动隐藏时间 |

## 5. 生产接口要点

完整协议见 [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) 和 [API-PROTOCOL.md](API-PROTOCOL.md)。生产最关键的是音频输入和视频输出。

### 5.1 音频输入

TTS 连接：

```text
ws://<livetalking-host>:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

消息顺序：

```text
TEXT   {"type":"start","task_id":"...","sample_rate":16000,"channels":1,"sample_width":2}
BINARY PCM chunk
BINARY PCM chunk
TEXT   {"type":"end","task_id":"...","reason":"completed"}
```

音频格式推荐：

| 项 | 推荐 |
| --- | --- |
| 编码 | PCM little-endian |
| 采样率 | `16000 Hz` |
| 声道 | mono |
| 位深 | signed 16-bit |
| chunk | `20-80ms`，常用 `40ms` |

音频太短或 chunk 间隔不稳定，会造成嘴部和 speaking/idle 状态抖动。

### 5.2 视频输出

PPT 桌面容器内 overlay 推荐：

```text
ws://<livetalking-host>:8050/alpha/ws?format=rgba&fps=25&max_height=720
```

该接口只输出透明视频帧，不包含音频。生产中通常由 TTS 或机器人硬件播放音频，避免多个端重复出声。

浏览器测试或跨机器 Web 预览可用：

```text
POST /alpha/webrtc/packed_offer
```

packed WebRTC 把 color 和 alpha 放到同一条视频轨，接收端需要解包合成透明画面。PPT 桌面容器生产链路优先用 `/alpha/ws`。

## 6. 日志和排障

### 6.1 快速检查

```bash
ss -ltnp | rg ':(8036|8050|8010|3100)\b'
curl http://127.0.0.1:8050/api/admin/config
curl http://127.0.0.1:8010/health
docker ps --format 'table {{.Names}}\t{{.Ports}}\t{{.Status}}'
docker logs ppt-ctrl --tail 120
```

LiveTalking 运行日志重点看：

```text
streamout alpha video fps=...
alpha frame publish fps=...
motion clip loaded ...
```

overlay 日志重点看：

```text
connected
recv_fps=...
draw_fps=...
shape=...
avatar=(x,y,w,h)
last_error=...
```

### 6.2 常见问题

| 现象 | 处理 |
| --- | --- |
| 远程桌面没有数字人 | 确认 `DIGITAL_HUMAN_ENABLE=1`、容器内能访问 `DIGITAL_HUMAN_LIVETALKING_URL`、LiveTalking 开了 `LIVETALKING_ALPHA_OUTPUT=1` |
| 容器连不上 LiveTalking | 容器内不能用宿主机 `127.0.0.1`，用 `host.docker.internal` 或宿主机网关 IP |
| 数字人黑屏 | 看 overlay `last_error`，确认 `/alpha/ws?format=rgba` 有帧，必要时检查 `DIGITAL_HUMAN_WAYLAND_DISPLAY` |
| PPT 能打开但 overlay 不在画面里 | overlay 必须运行在 Selkies 捕获的同一 Wayland 层，本环境实测常用 `wayland-1` |
| 播放声音重复 | TTS、Web、overlay 只保留一个实际播放端 |
| 说话时抖动 | 音频流太短或不连续，确保 start 后持续推 PCM chunk，再发送 end |
| 切换动作卡顿 | 增大 `LIVETALKING_MOTION_CACHE_CLIPS`，开启 `LIVETALKING_MOTION_PRELOAD` 和 `LIVETALKING_MOTION_PREFETCH` |
| FPS 不稳 | 先看 LiveTalking 输出 fps，再看 overlay `recv_fps/draw_fps`，区分推理瓶颈和显示瓶颈 |

## 7. 文档入口

| 文档 | 什么时候看 |
| --- | --- |
| [README-LOCAL.md](../README-LOCAL.md) | 本地研发、模型制作、测试客户端入口 |
| [DIGITAL-HUMAN-EXTERNAL-API.md](DIGITAL-HUMAN-EXTERNAL-API.md) | 外部模块只需要看暴露接口时 |
| [GZHU-PPT-CTRL-INTEGRATION.md](GZHU-PPT-CTRL-INTEGRATION.md) | 理解为什么数字人显示放在 ppt-ctrl 桌面容器里 |
| [SPEAKING-MOTION-CLIPS.md](SPEAKING-MOTION-CLIPS.md) | 制作多动作 avatar |
| `gzhu-robot/src/ppt-ctrl/docs/container-mode.md` | ppt-ctrl 容器自身配置和排障 |
