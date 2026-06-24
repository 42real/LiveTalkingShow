# 数字人外部接口规范

## 概览

本文描述当前数字人接入方案对外使用的接口。当前显示方式固定为浏览器叠加页：

```text
TTS / tts-seed / robot-tts
  -> LiveTalking /alpha/input/audio
LiveTalking
  -> /alpha/webrtc/packed_offer 输出 packed color+alpha WebRTC
ppt-ctrl
  -> /classroom-overlay 页面代理 PPT 桌面和 LiveTalking 数字人流
浏览器
  -> 显示 PPT + 透明数字人
```

本文只覆盖当前对接需要的接口。LiveTalking 原项目 legacy 接口、avatar 制作接口、测试客户端专用接口不作为当前外部契约。

## Base URL

| 服务 | 默认地址 | 实现 | 说明 |
| --- | --- | --- | --- |
| LiveTalking | `http://localhost:8050` | `aiohttp.web` | 数字人推理、音频输入、packed WebRTC 输出。 |
| ppt-ctrl | `http://localhost:8010` | FastAPI | PPT 控制、浏览器叠加页、Selkies/LiveTalking 代理。 |
| TTS 服务 | `http://localhost:8036` | robottts/tts-seed 兼容接口 | 文本转语音，并把 PCM 推给 LiveTalking。 |

## 当前接口总览

### LiveTalking 已实现接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/alpha/session` | 创建或复用当前数字人 session。 |
| `GET` | `/alpha/input/audio` | WebSocket，接收外部 TTS 推送的 PCM 音频。 |
| `POST` | `/alpha/webrtc/packed_offer` | 浏览器叠加页视频输出接口，返回 WebRTC answer。 |
| `GET` | `/api/admin/sessions` | 查询当前 session、说话状态、动作缓存状态。 |
| `GET` | `/api/admin/config` | 查询当前 LiveTalking 启动配置。 |
| `POST` | `/interrupt_talk` | 中断当前说话队列。 |
| `POST` | `/alpha/close` | 关闭当前或指定 alpha session。 |
| `POST` | `/motion/select` | 切换 speaking/idle 动作素材。 |
| `GET` / `POST` | `/alpha/mouth_motion` | 伪音频动嘴开关，仅用于联调或无真实音频场景。 |
| `POST` | `/alpha/speak` | 文本朗读联调接口，LiveTalking 自己调用配置的 TTS。 |

### ppt-ctrl 已实现接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/health` | 服务存活检查。 |
| `GET` | `/status` | 查询 PPT 放映状态。 |
| `POST` | `/open` | 打开 PPT 并进入放映。 |
| `POST` | `/close` | 关闭 PPT。 |
| `POST` | `/next` | 下一页。 |
| `POST` | `/prev` | 上一页。 |
| `POST` | `/goto` | 跳转到指定页，字段为 `slide`，从 0 开始。 |
| `GET` | `/classroom-overlay` | 浏览器叠加页入口。 |
| `GET` | `/selkies`、`/selkies/{path}` | 代理 Selkies HTTP 资源。 |
| `WS` | `/selkies/websockets` | 代理 Selkies WebSocket。 |
| `GET/POST/...` | `/livetalking`、`/livetalking/{path}` | 代理 LiveTalking HTTP 请求。 |
| `WS` | `/livetalking/{path}` | 代理 LiveTalking WebSocket。 |

### TTS 已实现接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/tts/task/start` | 发起 TTS 任务，并将音频推到 `target_hardware`。 |

### 待实现接口

| 方法 | 路径 | 规划用途 |
| --- | --- | --- |
| `POST` | `/digital-human/show` | 由 ppt-ctrl 生成或广播浏览器叠加页显示配置。 |
| `POST` | `/digital-human/hide` | 通知显示端隐藏或断开数字人层。 |
| `POST` | `/digital-human/layout` | 设置数字人在浏览器页面内的位置、尺寸和播放开关。 |
| `GET` | `/digital-human/status` | 查询浏览器叠加页连接和布局状态。 |

当前代码没有 `/digital-human/*` 路由，不能作为实际调用入口。

## LiveTalking 接口

LiveTalking 通用成功响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {}
}
```

LiveTalking 业务错误通常仍返回 HTTP 200，调用方需要检查 `code`：

```json
{
  "code": -1,
  "msg": "session not found"
}
```

### `POST /alpha/session`

创建或复用数字人 session。当前业务通常只维护一个 session。

请求：

```json
{
  "reuse": true,
  "sessionid": "",
  "avatar": "teacher_avatar"
}
```

字段：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `reuse` | bool | 否 | `true` | 是否复用默认 alpha session。 |
| `sessionid` | string | 否 | 空 | 指定 session ID；为空时服务端生成或复用默认 session。 |
| `avatar` | string | 否 | 启动参数 `AVATAR_ID` | 指定 `data/avatars/<avatar>`。一般启动时已固定，不需要每次传。 |

响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessionid": "123456"
  }
}
```

### `GET /alpha/input/audio`

WebSocket。生产主输入接口。TTS 服务连接该接口，把真实 PCM 音频推给 LiveTalking。

```http
GET /alpha/input/audio?sessionid=123456&interrupt=1
Upgrade: websocket
```

Query：

| 参数 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `sessionid` | string | 否 | 默认 alpha session | 目标数字人 session。 |
| `interrupt` | bool | 否 | `1` | `1` 表示新音频任务打断当前说话；`0` 表示不主动打断。 |

消息顺序：

```text
TTS -> LiveTalking  TEXT   start JSON
LiveTalking -> TTS  TEXT   started JSON
TTS -> LiveTalking  BINARY PCM chunk
TTS -> LiveTalking  BINARY PCM chunk
TTS -> LiveTalking  TEXT   end JSON
LiveTalking closes websocket
```

`start`：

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

`started`：

```json
{
  "type": "started",
  "task_id": "demo-001",
  "sessionid": "123456"
}
```

`end`：

```json
{
  "type": "end",
  "task_id": "demo-001",
  "reason": "completed"
}
```

音频格式：

| 项 | 当前约定 |
| --- | --- |
| 编码 | PCM little-endian |
| 采样率 | `16000 Hz` |
| 声道 | mono |
| 位深 | signed 16-bit，`sample_width=2` |
| chunk | `20-80ms`，常用 `40ms` |

语义：

- 音频 chunk 太短或间隔太大，会导致 speaking/idle 状态频繁切换。
- 同一段音频只保留一个播放端，避免 TTS 端、浏览器 WebRTC audio track、机器人硬件重复出声。
- LiveTalking 可以做重采样，但当前对接应尽量让 TTS 直接输出 `16kHz mono PCM16`。

### `POST /alpha/webrtc/packed_offer`

浏览器叠加页视频输出接口。接收浏览器 WebRTC offer，返回 answer。视频轨为 packed color+alpha：左半为 color，右半为 alpha mask。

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

字段：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `sdp` | string | 是 | 无 | 浏览器生成的 offer SDP。 |
| `type` | string | 是 | `offer` | SDP 类型。 |
| `sessionid` | string | 否 | 默认 alpha session | 目标数字人 session。 |
| `max_width` | int | 否 | `0` | 输出最大宽度，`0` 表示不限制。 |
| `max_height` | int | 否 | `0` | 输出最大高度，常用 `720`。 |
| `fps` | number | 否 | `0` | 输出帧率上限，`0` 表示使用服务端默认。 |

响应：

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

| 内容 | 处理 |
| --- | --- |
| 视频左半 | color 图像。 |
| 视频右半 | alpha mask。 |
| 合成 | 浏览器用 WebGL/canvas 将 color + alpha 合成为透明数字人。 |
| 音频 | WebRTC audio track，可播放也可静音。 |

### `GET /api/admin/sessions`

查询当前活跃 session。

响应示例：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessions": [
      {
        "sessionid": "123456",
        "speaking": false,
        "recording": false,
        "model": "wav2lip",
        "avatar_id": "teacher_avatar",
        "transport": "webrtc",
        "batch_size": 4,
        "fake_mouth_motion": {
          "enabled": false
        },
        "motion_cache": {
          "cached_clips": 2,
          "hits": 120,
          "misses": 2
        }
      }
    ]
  }
}
```

### `GET /api/admin/config`

查询当前 LiveTalking 启动配置。

响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "config": {
      "model": "wav2lip",
      "avatar_id": "teacher_avatar",
      "listenport": 8050,
      "transport": "webrtc",
      "alpha_output": true
    }
  }
}
```

### `POST /interrupt_talk`

中断当前说话队列。

请求：

```json
{
  "sessionid": "123456"
}
```

响应：

```json
{
  "code": 0,
  "msg": "ok"
}
```

### `POST /alpha/close`

关闭当前或指定 alpha session。

请求：

```json
{
  "sessionid": "123456"
}
```

响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessionid": "123456"
  }
}
```

### `GET /motion/clips`

查询当前 avatar 的动作素材列表。用于拿到可传给 `/motion/select` 的 `action_id`。

常用 Query：

| 参数 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `sessionid` | string | 否 | 默认 alpha session | 当前 session。 |
| `avatar_id` | string | 否 | 当前 session 的 avatar | 指定 avatar。 |
| `kind` | enum | 否 | `speaking` | `speaking` 或 `idle`。 |

响应字段以当前 avatar 的 `motion.json` 和动作 metadata 为准。

### `POST /motion/select`

切换当前 session 的 speaking 或 idle 动作素材。

请求：

```json
{
  "sessionid": "123456",
  "kind": "speaking",
  "action_id": "auto"
}
```

字段：

| 字段 | 类型 | 必填 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `sessionid` | string | 否 | session ID | 为空时使用默认 alpha session。 |
| `kind` | enum | 否 | `speaking` / `idle` | 要设置的动作状态。 |
| `action_id` | string | 否 | `auto`、具体动作 ID、空字符串 | `auto` 使用动作池；具体 ID 固定动作；空字符串回到默认帧。 |

响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessionid": "123456",
    "kind": "speaking",
    "selected": "talk01"
  }
}
```

### `GET/POST /alpha/mouth_motion`

伪音频动嘴接口。当前用于联调、演示、无真实音频时的占位效果。真实业务音频应使用 `/alpha/input/audio`。

查询：

```http
GET /alpha/mouth_motion?sessionid=123456
```

开启：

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

字段：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `enabled` | bool | POST 是 | 无 | 是否启用伪音频动嘴。 |
| `mode` | string | 否 | `random` | 伪音频模式。 |
| `amplitude` | number | 否 | `0.16` | 嘴部运动幅度，范围 `0.01-1.0`。 |
| `mute_output` | bool | 否 | `true` | 是否静音伪音频输出。 |
| `pause_on_real_audio` | bool | 否 | `true` | 真实音频到来时是否暂停伪音频。 |
| `idle_timeout` | number | 否 | `0.35` | 真实音频结束后多久恢复伪音频，范围 `0-5.0` 秒。 |
| `max_queue_chunks` | int | 否 | `1` | 伪音频最多排队 chunk 数，范围 `1-20`。 |

### `POST /alpha/speak`

文本朗读联调接口。LiveTalking 调用自身配置的 TTS，再驱动数字人。生产链路更常用 TTS 直接推 `/alpha/input/audio`。

请求：

```json
{
  "sessionid": "123456",
  "text": "你好，我是数字人。",
  "type": "echo",
  "interrupt": true,
  "tts": {
    "voice_id": 0,
    "mode": "instruct2",
    "prompts": "请自然清晰地朗读。"
  }
}
```

字段：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `text` | string | 是 | 无 | 要朗读的文本。 |
| `type` | enum | 否 | `echo` | `echo` 直接朗读；`chat` 走 LLM 回答流程。 |
| `interrupt` | bool | 否 | `true` | 是否打断当前说话。 |
| `tts` | object | 否 | 空 | 传给当前 TTS 插件的参数。 |

## ppt-ctrl 接口

### `GET /health`

服务存活检查。

响应：

```json
{
  "status": "ok"
}
```

### `GET /status`

查询 PPT 状态。响应由 `SlideShow.ppt_status()` 返回，包含是否打开、当前页、总页数等状态字段。

### `POST /open`

打开 PPT 并进入 LibreOffice 放映。

请求：

```json
{
  "path": "/workspace/runtime/course/demo.pptx"
}
```

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `path` | string | 是 | PPT 文件路径。容器模式下必须是容器内路径。 |

错误：

| HTTP Code | Error | 说明 |
| --- | --- | --- |
| `404` | `NotFound` | 文件不存在。 |
| `400` | `InvalidRequest` | 请求参数错误。 |
| `500` | `InternalError` | LibreOffice/UNO 或内部错误。 |

### `POST /next`

切到下一页。

请求：

```json
{}
```

### `POST /prev`

切到上一页。

请求：

```json
{}
```

### `POST /goto`

跳转到指定页。

请求：

```json
{
  "slide": 3
}
```

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `slide` | int | 是 | 页码，从 `0` 开始。 |

### `POST /close`

关闭 PPT。

请求：

```json
{}
```

### `GET /classroom-overlay`

浏览器叠加页入口。该页面在浏览器内同时显示 PPT 桌面和透明数字人。

常用 URL：

```text
https://<ppt-ctrl-host>:<https-port>/classroom-overlay?readonly=1&max_height=720&fps=25&autoconnect=1
```

Query：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `readonly` | bool | `1` | `1` 时 Selkies iframe 不接收鼠标，前台只操作数字人控制栏。 |
| `max_height` | int | `720` | 请求 LiveTalking 输出最大高度。 |
| `max_width` | int | `0` | 请求 LiveTalking 输出最大宽度，`0` 表示不限制。 |
| `fps` | number | `25` | 请求 LiveTalking 输出帧率上限。 |
| `x` / `y` | int | 页面默认 | 数字人初始位置。 |
| `width` / `height` | int | `405/720` | 初始显示尺寸，连接后按真实帧比例缩放。 |
| `autoconnect` | bool | `0` | `1` 表示页面加载后自动连接 LiveTalking。 |
| `livetalking` | URL | `/livetalking` 代理 | 可选，直接指定 LiveTalking 地址；一般不用。 |
| `desktop` | URL | `/selkies/` 代理 | 可选，直接指定 Selkies 地址；一般不用。 |

局域网访问通常要使用 HTTPS，否则 Selkies 前端可能提示需要安全连接。

### `/selkies` 代理接口

`ppt-ctrl` 代理 Selkies 桌面，供 `/classroom-overlay` 使用：

```http
GET /selkies
GET /selkies/{path}
WS  /selkies/websockets
```

上游由 `SELKIES_PROXY_URL` 配置。

### `/livetalking` 代理接口

`ppt-ctrl` 代理 LiveTalking，供 `/classroom-overlay` 使用：

```http
GET/POST/... /livetalking/{path}
WS           /livetalking/{path}
```

上游由 `LIVETALKING_PROXY_URL` 配置。

## TTS 任务接口

TTS 服务不是 LiveTalking 的一部分，但当前链路要求它支持 robottts/tts-seed 兼容的任务接口。

### `POST /tts/task/start`

请求：

```json
{
  "task_id": "demo-001",
  "text": "这段话由外部 TTS 生成音频，再推给 LiveTalking。",
  "voice_id": 0,
  "mode": "instruct2",
  "prompts": "请自然清晰地朗读。",
  "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?sessionid=123456&interrupt=1"
}
```

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `task_id` | string | 否 | 业务任务 ID，用于日志串联。 |
| `text` | string | 是 | 要合成的文本。 |
| `voice_id` | int/string | 否 | TTS 音色。 |
| `mode` | string | 否 | TTS 模式，例如 `instruct2`。 |
| `prompts` | string | 否 | 朗读风格或提示词。 |
| `target_hardware` | string | 是 | LiveTalking 音频输入 WebSocket 地址。 |

## 运行语义

- 当前只维护一个主要数字人 session，调用方可以显式传 `sessionid`，也可以依赖默认 alpha session。
- 输入音频是嘴型和 speaking/idle 状态的真实驱动源。
- 浏览器叠加页使用 packed WebRTC，color 和 alpha 在同一条视频轨里，避免双轨不同步。
- PPT 控制和数字人推理彼此独立：ppt-ctrl 不做 TTS、不接收 PCM、不生成数字人视频。
- `/classroom-overlay` 是当前显示入口；`/digital-human/*` 尚未实现。

## 当前配置面

配置优先级：

```text
ENV > .env > config.yaml
```

LiveTalking 常用环境变量：

```bash
LIVETALKING_HOST=0.0.0.0
LIVETALKING_PORT=8050
LIVETALKING_MODEL=wav2lip
AVATAR_ID=teacher_avatar
LIVETALKING_BATCH_SIZE=4
LIVETALKING_ALPHA_OUTPUT=1
LIVETALKING_TTS=robottts
TTS_SERVER_URL=http://127.0.0.1:8036
ROBOTTTS_MODE=instruct2
```

ppt-ctrl 当前叠加页相关环境变量：

```bash
PPT_PORT=8010
SELKIES_PROXY_URL=https://127.0.0.1:3100
SELKIES_PROXY_VERIFY_TLS=0
LIVETALKING_PROXY_URL=http://127.0.0.1:8050
LIVETALKING_PROXY_VERIFY_TLS=0
```

## 使用示例

创建 session：

```bash
curl -X POST http://127.0.0.1:8050/alpha/session \
  -H "Content-Type: application/json" \
  -d '{"reuse":true}'
```

打开 PPT：

```bash
curl -X POST http://127.0.0.1:8010/open \
  -H "Content-Type: application/json" \
  -d '{"path":"/workspace/runtime/course/demo.pptx"}'
```

打开浏览器叠加页：

```text
https://127.0.0.1:8010/classroom-overlay?readonly=1&max_height=720&fps=25&autoconnect=1
```

推送 TTS 任务：

```bash
curl -X POST http://127.0.0.1:8036/tts/task/start \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "demo-001",
    "text": "你好，现在开始讲解这一页内容。",
    "voice_id": 0,
    "mode": "instruct2",
    "prompts": "请自然清晰地朗读。",
    "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?interrupt=1"
  }'
```

查询状态：

```bash
curl http://127.0.0.1:8050/api/admin/sessions
curl http://127.0.0.1:8010/status
```
