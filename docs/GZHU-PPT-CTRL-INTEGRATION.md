# LiveTalking 接入 ppt-ctrl 显示方案

本文描述如何把 LiveTalking 数字人接入 `/home/szh/projects/gzhu-robot/src/ppt-ctrl`，让数字人显示在 PPT 放映画面上方，并由 `gzhu-robot` 的 TTS 音频流驱动说话。

## 目标

最快接入形态（不接入音频流驱动，开关切换讲话状态以进行模拟）：
```text
orchestrator
  -> LiveTalking: 创建数字人 session
  -> ppt-ctrl: 显示、隐藏、调整数字人窗口

ppt-ctrl 所在显示机器
  -> LibreOffice 放映窗口
  -> 数字人透明 overlay 窗口

```
最终运行形态：

```text
orchestrator
  -> ppt-ctrl: 打开、翻页、关闭 PPT
  -> LiveTalking: 创建数字人 session
  -> ppt-ctrl: 显示、隐藏、调整数字人窗口
  -> tts-seed: 发起 TTS 任务

tts-seed
  -> LiveTalking: 推送 PCM 音频流

ppt-ctrl 所在显示机器
  -> LibreOffice 放映窗口
  -> 数字人透明 overlay 窗口
```

核心边界：

| 模块 | 职责 |
| --- | --- |
| `ppt-ctrl` | 管理 LibreOffice 放映窗口；管理数字人 overlay 窗口的位置、尺寸、显示状态。 |
| `LiveTalking` | 接收音频流；生成数字人视频帧；提供 WebRTC/alpha WebSocket 输出。 |
| `tts-seed` | 合成音频；按 WebSocket 协议把 PCM 推给 LiveTalking。 |
| `orchestrator` | 串联 PPT 控制、数字人 session、TTS 任务和展示状态。 |

数字人不写入 PPT 文件，也不作为 PPT 内部对象插入。它作为一个独立透明窗口叠在放映窗口上方。

## 当前 ppt-ctrl 基础

`ppt-ctrl` 是 FastAPI 服务，默认端口 `8010`，配置优先级为：

```text
ENV > .env > config.yaml
```

已有接口：

| 接口 | 作用 |
| --- | --- |
| `POST /open` | 打开 PPT 并进入放映。 |
| `POST /next` | 下一页。 |
| `POST /prev` | 上一页。 |
| `POST /goto` | 跳转页面。 |
| `POST /close` | 关闭放映。 |
| `POST /subtitle/show` | 在当前页显示字幕。 |
| `POST /subtitle/clear` | 清除字幕。 |
| `GET /status` | 查询 PPT 状态。 |

`ppt-ctrl` 依赖本地图形会话和 LibreOffice/UNO。这个特点正好适合让它管理“同一显示器上的数字人 overlay 窗口”。

## 推荐方案

推荐采用：

```text
ppt-ctrl 内置 DigitalHumanManager
  -> 启动/停止一个 overlay 客户端进程
  -> overlay 客户端连接 LiveTalking packed alpha WebRTC
  -> overlay 客户端创建透明无边框置顶窗口
```

原因：

| 点 | 说明 |
| --- | --- |
| 显示归属清晰 | PPT 和数字人都在 `ppt-ctrl` 所在显示环境里。 |
| 远程部署可用 | LiveTalking 可以在另一台机器，overlay 客户端通过 WebRTC 拉流。 |
| 透明效果可保留 | `packed alpha WebRTC` 把 color 和 alpha 放在同一视频帧里，接收端合成透明画面。 |
| 不影响 PPT 文件 | 关闭 overlay 后 PPT 文件没有额外数字人内容。 |

## 输出链路选择

### 默认：packed alpha WebRTC

用于局域网远程透明显示，也是接入 `ppt-ctrl` 的默认方案。

```text
ppt-ctrl overlay client
  -> POST http://<livetalking-host>:8050/alpha/webrtc/packed_offer
  -> 收到 audio track + packed video track
  -> canvas/WebGL 合成透明画面
  -> 显示到置顶透明窗口
```

LiveTalking 接口：

```http
POST /alpha/webrtc/packed_offer
Content-Type: application/json
```

请求：

```json
{
  "sdp": "v=0...",
  "type": "offer",
  "sessionid": "123456",
  "max_width": 0,
  "max_height": 720,
  "fps": 25
}
```

返回：

```json
{
  "sdp": "v=0...",
  "type": "answer",
  "sessionid": "123456",
  "tracks": {
    "audio": "audio",
    "packed": "video-0",
    "packing": "left=color,right=alpha"
  }
}
```

接收端处理：

| 内容 | 处理方式 |
| --- | --- |
| 左半视频 | color 图像。 |
| 右半视频 | alpha mask。 |
| 合成方式 | canvas/WebGL 将 color + alpha 合成透明图。 |
| 音频 | 播放 WebRTC audio track，或按部署策略静音。 |

### 同机备选：alpha WebSocket

LiveTalking 和 `ppt-ctrl` 在同一台显示机器时可以选：

```text
GET /alpha/ws?format=bgra&max_height=720&fps=25
GET /alpha/audio
```

特点：

| 点 | 说明 |
| --- | --- |
| 透明 | 直接拿 BGRA/RGBA/PNG/WebP 帧，透明质量最好。 |
| 协议 | 自定义 `LTAF` 帧协议。 |
| 远程能力 | raw 帧带宽大，远程不优先选。 |

## 新增 ppt-ctrl 接口

建议在 `ppt-ctrl` 增加以下接口。它们只管理显示，不处理 TTS 和嘴型推理。

### `POST /digital-human/show`

显示或更新数字人 overlay。

请求：

```json
{
  "livetalking_base_url": "http://127.0.0.1:8050",
  "sessionid": "123456",
  "mode": "webrtc_packed",
  "x": 1200,
  "y": 220,
  "width": 420,
  "height": 720,
  "max_video_height": 720,
  "fps": 25,
  "always_on_top": true,
  "click_through": true,
  "play_audio": true
}
```

字段：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `livetalking_base_url` | string | 配置项 | LiveTalking HTTP 地址。 |
| `sessionid` | string | 空 | 已创建的 LiveTalking session；为空时可由 overlay 客户端或 manager 创建。 |
| `mode` | enum | `webrtc_packed` | `webrtc_packed` 或 `alpha_ws`。 |
| `x` / `y` | int | 配置项 | overlay 左上角屏幕坐标。 |
| `width` / `height` | int | 配置项 | overlay 逻辑窗口尺寸。 |
| `max_video_height` | int | `720` | 请求 LiveTalking 输出的最大视频高度。 |
| `fps` | int | `25` | 显示帧率上限。 |
| `always_on_top` | bool | `true` | 是否置顶。 |
| `click_through` | bool | `true` | 是否鼠标穿透，让点击落到 PPT。 |
| `play_audio` | bool | `true` | overlay 是否播放 LiveTalking 输出音频。 |

响应：

```json
{
  "success": true,
  "visible": true,
  "mode": "webrtc_packed",
  "sessionid": "123456",
  "pid": 23456,
  "window": {
    "x": 1200,
    "y": 220,
    "width": 420,
    "height": 720
  }
}
```

### `POST /digital-human/hide`

隐藏数字人 overlay，保留或停止 overlay 进程由配置决定。

请求：

```json
{
  "stop_process": false
}
```

响应：

```json
{
  "success": true,
  "visible": false
}
```

### `POST /digital-human/layout`

运行中调整位置和尺寸。

请求：

```json
{
  "x": 1180,
  "y": 240,
  "width": 460,
  "height": 760,
  "click_through": true,
  "always_on_top": true
}
```

响应：

```json
{
  "success": true,
  "visible": true,
  "window": {
    "x": 1180,
    "y": 240,
    "width": 460,
    "height": 760
  }
}
```

### `GET /digital-human/status`

查询 overlay 状态。

响应：

```json
{
  "enabled": true,
  "visible": true,
  "mode": "webrtc_packed",
  "sessionid": "123456",
  "livetalking_base_url": "http://127.0.0.1:8050",
  "pid": 23456,
  "connected": true,
  "last_error": "",
  "window": {
    "x": 1200,
    "y": 220,
    "width": 420,
    "height": 720
  }
}
```

### `POST /digital-human/mouth-motion`

可选代理接口。`ppt-ctrl` 自己不生成嘴型，只把请求转发给 LiveTalking：

```text
ppt-ctrl /digital-human/mouth-motion
  -> LiveTalking /alpha/mouth_motion
```

请求：

```json
{
  "sessionid": "123456",
  "enabled": true,
  "mode": "random",
  "amplitude": 0.16,
  "mute_output": true,
  "pause_on_real_audio": true,
  "idle_timeout": 0.35
}
```

响应直接透传 LiveTalking 结果：

```json
{
  "success": true,
  "sessionid": "123456",
  "enabled": true
}
```

如果 orchestrator 能直接访问 LiveTalking，也可以不在 `ppt-ctrl` 增加这个代理接口，直接调用 `POST /alpha/mouth_motion`。

## 新增配置

建议在 `ppt-ctrl` 的 `config.yaml` 增加：

```yaml
digital_human:
  enabled: true
  mode: "webrtc_packed"
  livetalking_base_url: "http://127.0.0.1:8050"
  default_sessionid: ""
  default_x: 1200
  default_y: 220
  default_width: 420
  default_height: 720
  max_video_height: 720
  fps: 25
  always_on_top: true
  click_through: true
  play_audio: true
  auto_show_on_open: false
  overlay_command: ""
```

对应 `.env.example`：

```env
DIGITAL_HUMAN_ENABLED=true
DIGITAL_HUMAN_MODE=webrtc_packed
DIGITAL_HUMAN_LIVETALKING_BASE_URL=http://127.0.0.1:8050
DIGITAL_HUMAN_DEFAULT_SESSIONID=
DIGITAL_HUMAN_DEFAULT_X=1200
DIGITAL_HUMAN_DEFAULT_Y=220
DIGITAL_HUMAN_DEFAULT_WIDTH=420
DIGITAL_HUMAN_DEFAULT_HEIGHT=720
DIGITAL_HUMAN_MAX_VIDEO_HEIGHT=720
DIGITAL_HUMAN_FPS=25
DIGITAL_HUMAN_ALWAYS_ON_TOP=true
DIGITAL_HUMAN_CLICK_THROUGH=true
DIGITAL_HUMAN_PLAY_AUDIO=true
DIGITAL_HUMAN_AUTO_SHOW_ON_OPEN=false
DIGITAL_HUMAN_OVERLAY_COMMAND=
```

配置含义：

| 配置 | 含义 |
| --- | --- |
| `DIGITAL_HUMAN_ENABLED` | 是否启用数字人显示管理接口。 |
| `DIGITAL_HUMAN_MODE` | 默认输出模式，建议 `webrtc_packed`。 |
| `DIGITAL_HUMAN_LIVETALKING_BASE_URL` | LiveTalking 服务地址。 |
| `DIGITAL_HUMAN_DEFAULT_SESSIONID` | 默认 session；为空时由请求传入或自动创建。 |
| `DIGITAL_HUMAN_DEFAULT_X/Y/WIDTH/HEIGHT` | 默认 overlay 位置和尺寸。 |
| `DIGITAL_HUMAN_MAX_VIDEO_HEIGHT` | 请求 LiveTalking 输出的最大视频高度。 |
| `DIGITAL_HUMAN_FPS` | 显示端请求帧率上限。 |
| `DIGITAL_HUMAN_ALWAYS_ON_TOP` | overlay 是否置顶。 |
| `DIGITAL_HUMAN_CLICK_THROUGH` | overlay 是否鼠标穿透。 |
| `DIGITAL_HUMAN_PLAY_AUDIO` | overlay 是否播放音频。 |
| `DIGITAL_HUMAN_AUTO_SHOW_ON_OPEN` | `POST /open` 成功后是否自动显示数字人。 |
| `DIGITAL_HUMAN_OVERLAY_COMMAND` | overlay 客户端启动命令；为空时使用默认内置命令。 |

仍保持 `ppt-ctrl` 的配置优先级：

```text
ENV > .env > config.yaml
```

## ppt-ctrl 内部改造

建议新增：

```text
src/ppt-ctrl/src/digital_human/
  __init__.py
  manager.py
  models.py
```

职责：

| 文件 | 内容 |
| --- | --- |
| `models.py` | Pydantic 请求/响应模型。 |
| `manager.py` | overlay 进程生命周期、状态、布局更新、LiveTalking 健康检查。 |
| `main.py` | 注册 `/digital-human/*` 路由。 |
| `config.py` | 增加 `DigitalHumanConfig` 并读取 ENV。 |

`DigitalHumanManager` 维护状态：

```text
enabled
visible
mode
sessionid
livetalking_base_url
pid
window geometry
connected
last_error
```

进程管理策略：

| 行为 | 策略 |
| --- | --- |
| `show` 时进程不存在 | 启动 overlay 客户端。 |
| `show` 时进程已存在 | 发送 layout/connect 更新，或重启。 |
| `hide stop_process=false` | 隐藏窗口，保留进程。 |
| `hide stop_process=true` | 结束 overlay 进程。 |
| `close` PPT | 默认隐藏 overlay；是否停止进程可配置。 |

## overlay 客户端要求

overlay 客户端可以独立打包，也可以先复用 LiveTalking `testclient/overlay` 的实现思路。正式接入 `ppt-ctrl` 时建议沉淀为一个可执行客户端：

```text
digital-human-overlay
  --livetalking-base-url http://127.0.0.1:8050
  --sessionid 123456
  --mode webrtc_packed
  --x 1200 --y 220 --width 420 --height 720
  --max-video-height 720
  --fps 25
  --always-on-top
  --click-through
  --play-audio
```

窗口能力：

| 能力 | 要求 |
| --- | --- |
| 透明背景 | 必须支持。 |
| 无边框 | 必须支持。 |
| 置顶 | 必须支持。 |
| 鼠标穿透 | 推荐支持，避免挡住 PPT 点击。 |
| 动态调整位置尺寸 | 推荐支持。 |
| WebRTC packed alpha 解码 | `webrtc_packed` 模式必须支持。 |
| alpha WebSocket 解码 | 同机模式可选支持。 |

Linux 桌面注意：

| 环境 | 注意点 |
| --- | --- |
| X11 | 置顶、无边框、鼠标穿透更容易稳定实现。 |
| Wayland | 鼠标穿透和全局置顶受桌面环境限制，可能需要特定 compositor 支持。 |
| 容器/VNC | 需要 overlay 和 LibreOffice 运行在同一个图形会话里。 |

## 调用时序

### 基础展示

```text
1. 启动 LiveTalking，开启 alpha 输出
2. 启动 ppt-ctrl
3. orchestrator -> POST /open
4. orchestrator -> POST LiveTalking /alpha/session
5. orchestrator -> POST ppt-ctrl /digital-human/show
6. overlay -> POST LiveTalking /alpha/webrtc/packed_offer
7. orchestrator -> POST tts-seed /tts/task/start
8. tts-seed -> WS LiveTalking /alpha/input/audio
9. LiveTalking 输出音视频，overlay 叠在 PPT 上
```

### 翻页讲解

```text
orchestrator -> POST /next 或 /goto
orchestrator -> POST /tts/task/start
tts-seed -> LiveTalking /alpha/input/audio
数字人继续显示在当前 overlay 位置
```

如果不同页面需要不同位置，可以在翻页后调用：

```http
POST /digital-human/layout
```

### 结束

```text
orchestrator -> POST /digital-human/hide
orchestrator -> POST /close
```

如果 `ppt-ctrl` 先收到 `/close`，建议自动隐藏 overlay，避免 PPT 已关闭但数字人还留在屏幕上。

## 与 TTS 的关系

最终数字人说话仍然由 LiveTalking 音频输入驱动。

`tts-seed` 请求示例：

```json
{
  "task_id": "ppt-speech-001",
  "text": "下面我们来看这一页的重点。",
  "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?sessionid=123456&interrupt=1"
}
```

声音播放策略：

| 策略 | 说明 |
| --- | --- |
| overlay 播放 | 使用 packed WebRTC audio track 或 `/alpha/audio`，声音从 PPT 显示机器出来。 |
| 机器人本体播放 | `tts-seed` 做 fanout，一路推 LiveTalking，一路推机器人硬件。 |
| 静音驱动 | LiveTalking 只驱动嘴型，音频输出由其他模块负责。 |

接入 `ppt-ctrl` 时建议先用 overlay 播放声音验证全链路；正式机器人场景再做 TTS fanout。

## 伪音频动嘴控制

有些课堂场景需要数字人在等待 TTS 或过渡讲解时保持“嘴部轻微运动”，例如模拟正在提示、思考或暖场。LiveTalking 提供一个外部控制接口，用伪音频驱动嘴型推理，但默认不播放伪音频声音。

### LiveTalking 接口

开启：

```http
POST /alpha/mouth_motion
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "enabled": true,
  "mode": "random",
  "amplitude": 0.16,
  "mute_output": true,
  "pause_on_real_audio": true,
  "idle_timeout": 0.35,
  "max_queue_chunks": 1
}
```

关闭：

```json
{
  "sessionid": "123456",
  "enabled": false
}
```

查询：

```http
GET /alpha/mouth_motion?sessionid=123456
```

返回：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "enabled": true,
    "mode": "random",
    "amplitude": 0.16,
    "mute_output": true,
    "pause_on_real_audio": true,
    "idle_timeout": 0.35,
    "max_queue_chunks": 1,
    "sessionid": "123456"
  }
}
```

字段：

| 字段 | 默认 | 范围/取值 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | 默认 alpha session | string | 目标 LiveTalking session。 |
| `enabled` | 必填 | `true` / `false` | 开启或关闭伪音频动嘴。 |
| `mode` | `random` | `random` / `sine` / `noise` | 伪音频形态；`random` 更像自然变化。 |
| `amplitude` | `0.16` | `0.01-1.0` | 动嘴幅度。过大可能嘴型夸张。 |
| `mute_output` | `true` | bool | 是否把伪音频输出静音。建议保持 `true`。 |
| `pause_on_real_audio` | `true` | bool | 真实 TTS 音频到来时是否暂停伪音频。建议保持 `true`。 |
| `idle_timeout` | `0.35` | `0-5.0` 秒 | 真实音频结束后等待多久恢复伪音频。 |
| `max_queue_chunks` | `1` | `1-20` | 伪音频最多允许排队的 chunk 数，值越小越不容易挡住真实 TTS。 |

实现行为：

| 行为 | 说明 |
| --- | --- |
| 驱动方式 | 后台线程按 20 ms chunk 向 avatar 输入伪 PCM。 |
| 嘴型链路 | 仍走 Wav2Lip/MuseTalk 原有音频特征和推理链路。 |
| 声音输出 | `mute_output=true` 时，输出端收到的是静音帧，不会听到伪音频。 |
| 真实音频优先 | `pause_on_real_audio=true` 时，真实 TTS 推流会暂停伪音频，避免排队影响正式朗读。 |
| 状态 | `/is_speaking` 会把伪动嘴视为 speaking，因为内部确实在跑说话嘴型。 |

### ppt-ctrl 使用方式

推荐由 orchestrator 直接控制 LiveTalking：

```text
POST ppt-ctrl /digital-human/show
POST LiveTalking /alpha/mouth_motion enabled=true
等待或暖场
POST tts-seed /tts/task/start
真实音频到来后伪动嘴自动暂停
真实音频结束后伪动嘴自动恢复
POST LiveTalking /alpha/mouth_motion enabled=false
POST ppt-ctrl /digital-human/hide
```

如果希望所有 PPT 展示相关控制都只打到 `ppt-ctrl`，则在 `ppt-ctrl` 增加 `POST /digital-human/mouth-motion` 代理接口，由它转发到 LiveTalking。

推荐调用：

```bash
curl -X POST "http://127.0.0.1:8050/alpha/mouth_motion" \
  -H "Content-Type: application/json" \
  -d '{
    "sessionid": "123456",
    "enabled": true,
    "mode": "random",
    "amplitude": 0.16,
    "mute_output": true,
    "pause_on_real_audio": true
  }'
```

## 异常处理

| 问题 | 判断方式 | 处理 |
| --- | --- | --- |
| LiveTalking 未启动 | `/digital-human/show` 检查 `livetalking_base_url` 失败 | 返回 `502` 或 `success=false`，记录 `last_error`。 |
| session 不存在 | packed offer 自动创建或返回错误 | 推荐先显式调用 `/alpha/session`。 |
| WebRTC 黑屏 | overlay 日志显示 ICE failed 或 no frame | 检查局域网 IP、端口、ICE 候选、浏览器安全策略。 |
| PPT 关闭后 overlay 未关闭 | `/close` 后状态仍 visible | `ppt_close` 中调用 manager.hide。 |
| overlay 挡住点击 | 鼠标无法操作 PPT | 打开 `click_through`。 |
| Wayland 不能置顶/穿透 | 窗口行为不稳定 | 优先用 X11 或固定 VNC/Xwayland 环境。 |
| 音画不同步 | 只用 alpha WS 视频、声音走其他设备 | 优先 packed WebRTC 同端播放，或做统一时钟/fanout。 |

## 验收标准

最小验收：

1. `ppt-ctrl /open` 能打开 PPT。
2. `LiveTalking /alpha/session` 能创建 session。
3. `ppt-ctrl /digital-human/show` 后屏幕出现透明数字人窗口。
4. `tts-seed` 推音频到 `/alpha/input/audio` 后数字人嘴型开始运动。
5. `ppt-ctrl /next`、`/goto` 时数字人仍在 PPT 上方显示。
6. `ppt-ctrl /digital-human/layout` 能调整位置和尺寸。
7. `ppt-ctrl /digital-human/hide` 后窗口消失。
8. `ppt-ctrl /close` 后 overlay 自动隐藏或状态可控。

性能验收：

| 项 | 建议目标 |
| --- | --- |
| 逻辑帧率 | 25 fps。 |
| 显示延迟 | 局域网内尽量低于 300 ms。 |
| 透明边缘 | 无明显黑边/白边。 |
| PPT 操作 | overlay 不阻挡翻页和点击。 |
| 稳定性 | 连续讲解 10 分钟无断流、黑屏、窗口丢失。 |

## 分阶段实施

### 第一阶段：外部 overlay 验证

不改 `ppt-ctrl` 业务代码，手动启动 overlay 客户端：

```text
LiveTalking running
ppt-ctrl running
manual overlay client running
tts-seed -> LiveTalking
```

目标是确认同屏叠加、透明、音频驱动都成立。

### 第二阶段：ppt-ctrl 管理 overlay

增加：

```text
POST /digital-human/show
POST /digital-human/hide
POST /digital-human/layout
GET /digital-human/status
```

`ppt-ctrl` 负责启动、隐藏、调整 overlay 进程。

### 第三阶段：orchestrator 编排

orchestrator 统一调用：

```text
/open
/alpha/session
/digital-human/show
/tts/task/start
/next 或 /goto
/digital-human/hide
/close
```

### 第四阶段：正式部署优化

补充：

| 项 | 内容 |
| --- | --- |
| 显示器选择 | 多屏时指定 overlay 落在哪个屏幕。 |
| 页面布局 | 不同 slide 可配置不同数字人位置。 |
| TTS fanout | 机器人本体和数字人同时收到音频。 |
| 自动恢复 | overlay 断线自动重连 LiveTalking。 |
| 日志打点 | 记录 WebRTC 状态、帧率、最后一帧时间、sessionid。 |
