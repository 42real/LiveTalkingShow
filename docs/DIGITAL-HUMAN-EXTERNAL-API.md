# 数字人对外接口规范

本文只写当前数字人接入方案中各模块对外暴露的接口。实现内部函数、LiveTalking 原项目 legacy 路由、avatar 制作后台接口、测试客户端接口不纳入本文。

当前模块：

| 模块 | 默认地址 | 说明 |
| --- | --- | --- |
| LiveTalking | `http://localhost:8050` | 接收音频流，生成数字人 WebRTC 音视频。 |
| ppt-ctrl | `http://localhost:8010` | 控制 PPT，提供浏览器叠加页。 |
| TTS / tts-seed / robot-tts | `http://localhost:8036` | 文本转语音，并把 PCM 推到 LiveTalking。 |

## 1. LiveTalking 对外接口

### 1.1 接口清单

| 方法 | 路径 | 状态 | 调用方 | 用途 |
| --- | --- | --- | --- | --- |
| `GET` | `/alpha/input/audio` | 已实现 | TTS 服务 | WebSocket，推送 PCM 音频驱动嘴型。 |
| `POST` | `/alpha/webrtc/packed_offer` | 已实现 | 浏览器叠加页 | 获取 packed color+alpha WebRTC 输出。 |
| `POST` | `/alpha/session` | 已实现 | 控制端 / 未来 ppt-ctrl | 创建或复用数字人 session。 |
| `POST` | `/alpha/close` | 已实现 | 控制端 / 运维 | 关闭数字人 session。 |
| `POST` | `/interrupt_talk` | 已实现 | 控制端 / 运维 | 中断当前说话队列。 |
| `GET` | `/api/admin/sessions` | 已实现 | 运维 / 调试 | 查询 session、说话状态、动作缓存。 |
| `GET` | `/api/admin/config` | 已实现 | 运维 / 调试 | 查询 LiveTalking 启动配置。 |
| `GET` | `/motion/clips` | 已实现 | 动作编排端 / 运维 | 查询 speaking/idle 动作素材。 |
| `POST` | `/motion/select` | 已实现 | 动作编排端 / 运维 | 切换 speaking/idle 动作素材。 |
| `GET/POST` | `/alpha/mouth_motion` | 已实现 | 联调工具 | 伪音频动嘴开关。 |
| `POST` | `/alpha/speak` | 已实现 | 联调工具 | 文本朗读联调。 |

生产音频驱动链路主要使用：

```text
/alpha/input/audio
/alpha/webrtc/packed_offer
```

`/alpha/session` 当前可直接调用；升级 ppt-ctrl 后建议由 `/digital-human/show` 统一托管 session。

### 1.2 通用响应

LiveTalking 成功响应：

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

### 1.3 `GET /alpha/input/audio`

WebSocket。TTS 服务把真实 PCM 音频推到该接口，LiveTalking 用音频驱动嘴型和 speaking/idle 状态。

```http
GET /alpha/input/audio?sessionid=123456&interrupt=1
Upgrade: websocket
```

Query：

| 参数 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `sessionid` | string | 否 | 默认 alpha session | 目标数字人 session。为空时自动创建或复用默认 session。 |
| `interrupt` | bool | 否 | `1` | `1` 打断当前说话；`0` 不主动打断。 |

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

### 1.4 `POST /alpha/webrtc/packed_offer`

浏览器叠加页的视频输出接口。请求体是浏览器生成的 WebRTC offer，响应是 LiveTalking 生成的 answer。

视频轨格式：packed color+alpha，左半是 color，右半是 alpha mask。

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
| `sessionid` | string | 否 | 默认 alpha session | 目标数字人 session。为空时自动创建或复用默认 session。 |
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

### 1.5 `POST /alpha/session`

创建或复用数字人 alpha session。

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
| `avatar` | string | 否 | 启动参数 `AVATAR_ID` | 指定 `data/avatars/<avatar>`。一般启动时已固定。 |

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

### 1.6 `POST /alpha/close`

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

### 1.7 `POST /interrupt_talk`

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

### 1.8 `GET /api/admin/sessions`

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

### 1.9 `GET /api/admin/config`

查询当前 LiveTalking 启动配置。

响应示例：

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

### 1.10 `GET /motion/clips`

查询当前 avatar 的动作素材列表。用于拿到可传给 `/motion/select` 的 `action_id`。

Query：

| 参数 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `sessionid` | string | 否 | 默认 alpha session | 当前 session。 |
| `avatar_id` | string | 否 | 当前 session 的 avatar | 指定 avatar。 |
| `kind` | enum | 否 | `speaking` | `speaking` 或 `idle`。 |

### 1.11 `POST /motion/select`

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

### 1.12 `GET/POST /alpha/mouth_motion`

伪音频动嘴接口。用于联调或无真实音频时的占位效果。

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

### 1.13 `POST /alpha/speak`

文本朗读联调接口。LiveTalking 调用自身配置的 TTS，再驱动数字人。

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

## 2. ppt-ctrl 对外接口

### 2.1 接口清单

| 方法 | 路径 | 状态 | 调用方 | 用途 |
| --- | --- | --- | --- | --- |
| `GET` | `/health` | 已实现 | 运维 / 控制端 | 服务存活检查。 |
| `GET` | `/status` | 已实现 | Orchestrator / 控制端 | 查询 PPT 状态。 |
| `POST` | `/open` | 已实现 | Orchestrator / 控制端 | 打开 PPT 并进入放映。 |
| `POST` | `/close` | 已实现 | Orchestrator / 控制端 | 关闭 PPT。 |
| `POST` | `/next` | 已实现 | Orchestrator / 控制端 | 下一页。 |
| `POST` | `/prev` | 已实现 | Orchestrator / 控制端 | 上一页。 |
| `POST` | `/goto` | 已实现 | Orchestrator / 控制端 | 跳转到指定页。 |
| `GET` | `/classroom-overlay` | 已实现 | 浏览器 / 投屏端 | PPT + 数字人浏览器叠加页。 |
| `GET/POST/...` | `/selkies`、`/selkies/{path}` | 已实现 | 浏览器叠加页 | Selkies HTTP 代理。 |
| `WS` | `/selkies/websockets` | 已实现 | 浏览器叠加页 | Selkies WebSocket 代理。 |
| `GET/POST/...` | `/livetalking`、`/livetalking/{path}` | 已实现 | 浏览器叠加页 | LiveTalking HTTP 代理。 |
| `WS` | `/livetalking/{path}` | 已实现 | 浏览器叠加页 / TTS 代理场景 | LiveTalking WebSocket 代理。 |
| `POST` | `/insert` | 已实现 | 控制端 | 插入图片。 |
| `POST` | `/insert-base64` | 已实现 | 控制端 | 插入 base64 图片。 |
| `POST` | `/insert-text` | 已实现 | 控制端 | 插入文本页。 |
| `POST` | `/subtitle/show` | 已实现 | 控制端 | 显示字幕。 |
| `POST` | `/subtitle/clear` | 已实现 | 控制端 | 清除字幕。 |
| `GET` | `/subtitle/status` | 已实现 | 控制端 | 查询字幕状态。 |

### 2.2 `GET /status`

查询 PPT 状态。响应由 `SlideShow.ppt_status()` 返回，包含是否打开、当前页、总页数等字段。

### 2.3 `POST /open`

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
| `409` | `PresentationNotOpen` | 需要 PPT 已打开但当前没有放映。 |
| `500` | `InternalError` | LibreOffice/UNO 或内部错误。 |

### 2.4 `POST /next`、`POST /prev`、`POST /close`

请求体为空：

```json
{}
```

### 2.5 `POST /goto`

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

### 2.6 `GET /classroom-overlay`

浏览器叠加页入口。该页面显示 Selkies PPT 桌面和 LiveTalking 透明数字人。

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
| `livetalking` | URL | `/livetalking` 代理 | 可选，直接指定 LiveTalking 地址。 |
| `desktop` | URL | `/selkies/` 代理 | 可选，直接指定 Selkies 地址。 |

局域网访问通常要使用 HTTPS。

## 3. TTS 对外接口

### 3.1 `POST /tts/task/start`

TTS 服务不是 LiveTalking 的一部分，但当前链路要求它支持 robottts/tts-seed 兼容的任务接口。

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

## 4. 待实现：ppt-ctrl 数字人控制接口

当前 `ppt-ctrl` 还没有 `/digital-human/*` 路由。升级后由 `ppt-ctrl` 对外暴露数字人显示控制接口，统一管理显示状态、布局、LiveTalking session 和音频输入地址。

### 4.1 接口清单

| 方法 | 路径 | 状态 | 调用方 | 用途 |
| --- | --- | --- | --- | --- |
| `POST` | `/digital-human/show` | 待实现 | Orchestrator / 控制端 | 显示数字人，返回叠加页地址和音频输入地址。 |
| `POST` | `/digital-human/hide` | 待实现 | Orchestrator / 控制端 | 隐藏数字人。 |
| `POST` | `/digital-human/layout` | 待实现 | Orchestrator / 控制端 | 设置数字人位置、尺寸、缩放和播放选项。 |
| `GET` | `/digital-human/status` | 待实现 | Orchestrator / 控制端 | 查询数字人显示状态。 |

### 4.2 `POST /digital-human/show`

请求：

```json
{
  "avatar_id": "teacher_avatar",
  "sessionid": "",
  "reuse": true,
  "autoconnect": true,
  "readonly": true,
  "layout": {
    "x": 1180,
    "y": 140,
    "width": 420,
    "height": 720,
    "scale": 1.0
  },
  "video": {
    "max_width": 0,
    "max_height": 720,
    "fps": 25,
    "play_audio": false
  }
}
```

响应：

```json
{
  "success": true,
  "sessionid": "123456",
  "overlay_url": "https://host:8010/classroom-overlay?readonly=1&autoconnect=1&sessionid=123456",
  "audio_input_ws": "ws://host:8050/alpha/input/audio?sessionid=123456&interrupt=1",
  "layout": {
    "x": 1180,
    "y": 140,
    "width": 420,
    "height": 720,
    "scale": 1.0
  },
  "video": {
    "max_width": 0,
    "max_height": 720,
    "fps": 25,
    "play_audio": false
  }
}
```

### 4.3 `POST /digital-human/hide`

请求：

```json
{
  "sessionid": "123456",
  "close_session": false
}
```

响应：

```json
{
  "success": true,
  "visible": false,
  "sessionid": "123456"
}
```

### 4.4 `POST /digital-human/layout`

请求：

```json
{
  "sessionid": "123456",
  "x": 1180,
  "y": 140,
  "width": 420,
  "height": 720,
  "scale": 1.0,
  "readonly": true,
  "play_audio": false
}
```

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | string | 否 | 目标数字人 session，空表示当前显示 session。 |
| `x` / `y` | int | 否 | 数字人显示区域左上角坐标，单位 px。 |
| `width` / `height` | int | 否 | 数字人显示区域尺寸，单位 px。 |
| `scale` | number | 否 | 页面显示缩放倍率，建议范围 `0.1-5.0`。 |
| `readonly` | bool | 否 | PPT iframe 是否只读。 |
| `play_audio` | bool | 否 | 浏览器是否播放 WebRTC audio track。 |

### 4.5 `GET /digital-human/status`

响应：

```json
{
  "configured": true,
  "visible": true,
  "sessionid": "123456",
  "overlay_url": "https://host:8010/classroom-overlay?readonly=1&autoconnect=1&sessionid=123456",
  "audio_input_ws": "ws://host:8050/alpha/input/audio?sessionid=123456&interrupt=1",
  "browser_connected": true,
  "last_seen_at": "2026-06-24T12:00:00+08:00",
  "layout": {
    "x": 1180,
    "y": 140,
    "width": 420,
    "height": 720,
    "scale": 1.0
  },
  "video": {
    "max_width": 0,
    "max_height": 720,
    "fps": 25,
    "play_audio": false
  }
}
```

## 5. 当前调用示例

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
curl http://127.0.0.1:8010/status
curl http://127.0.0.1:8050/api/admin/sessions
```
