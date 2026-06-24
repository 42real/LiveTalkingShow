# 数字人方案外部接口

本文只描述当前数字人方案需要暴露给外部模块的接口。内部调试接口、avatar 制作接口、动作素材上传接口、legacy 兼容接口不在本文范围内。

当前方案由三类服务组成：

```text
orchestrator / 业务控制端
  -> LiveTalking: 创建 session、输入音频、查询状态、选择动作
  -> ppt-ctrl: PPT 控制、浏览器叠加页入口和代理
  -> TTS 服务: 发起合成任务

TTS 服务
  -> LiveTalking: 推送 PCM 音频流

浏览器 / 显示端
  -> ppt-ctrl /classroom-overlay
  -> ppt-ctrl /selkies 代理获取 PPT 桌面
  -> ppt-ctrl /livetalking 代理获取数字人音视频
```

服务实现：

| 服务 | 实现 | 默认地址 | 说明 |
| --- | --- | --- | --- |
| LiveTalking | `aiohttp.web` | `http://127.0.0.1:8050` | 数字人推理、音频输入、视频输出。 |
| ppt-ctrl | FastAPI | `http://127.0.0.1:8010` | PPT 放映控制、Selkies/LiveTalking 代理和浏览器叠加页。 |
| TTS 服务 | robottts/tts-seed 兼容接口 | `http://127.0.0.1:8036` | 文字转音频，并把 PCM 推给 LiveTalking。 |

## 接入主链路

生产推荐使用真实音频流驱动：

```text
1. 控制端创建 LiveTalking session
2. 显示端打开 ppt-ctrl /classroom-overlay
3. 控制端调用 TTS 服务开始合成
4. TTS 服务把 PCM 音频推到 LiveTalking /alpha/input/audio
5. /classroom-overlay 通过 /livetalking 代理拉取透明视频输出
```

调用顺序：

```text
POST LiveTalking /alpha/session
GET  ppt-ctrl /classroom-overlay
POST TTS /tts/task/start
WS   TTS -> LiveTalking /alpha/input/audio
GET  LiveTalking /api/admin/sessions
```

## LiveTalking 接口

LiveTalking 成功响应：

```json
{"code": 0, "msg": "ok", "data": {}}
```

LiveTalking 业务错误通常仍为 HTTP 200，需要检查 `code`：

```json
{"code": -1, "msg": "error message"}
```

### 创建或复用数字人 session

```http
POST /alpha/session
Content-Type: application/json
```

请求：

```json
{
  "reuse": true,
  "sessionid": "",
  "avatar": "teacher_avatar"
}
```

字段：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `reuse` | bool | `true` | 是否复用默认 alpha session。当前业务通常只维护一个数字人，保持 `true`。 |
| `sessionid` | string | 空 | 指定 session ID。为空时服务端生成或复用默认 session。 |
| `avatar` | string | 启动配置 `AVATAR_ID` | 可选，指定 `data/avatars/<avatar>`。一般启动时已固定，不必每次传。 |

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

### 外部音频流驱动嘴型

这是生产主输入接口。TTS 服务连接该 WebSocket，把真实 PCM 音频推给 LiveTalking。

```http
GET /alpha/input/audio?sessionid=123456&interrupt=1
Upgrade: websocket
```

query：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | string | 默认 alpha session | 目标数字人 session。 |
| `interrupt` | bool | `1` | `1` 表示收到新任务时打断当前说话；`0` 表示不主动打断。 |

WebSocket 消息顺序：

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

PCM binary：

```text
格式：PCM little-endian
推荐：16000 Hz / mono / signed 16-bit / sample_width=2
chunk：建议 20-80ms；当前常用 40ms
```

`end`：

```json
{
  "type": "end",
  "task_id": "demo-001",
  "reason": "completed"
}
```

注意：

| 项 | 要求 |
| --- | --- |
| 连续性 | 音频过短或间隔太大，会导致说话状态频繁切换和嘴部抖动。 |
| 播放端 | 同一段音频只选择一个播放端，避免 TTS 端和 overlay/Web 同时出声。 |
| 重采样 | LiveTalking 可以处理重采样，但推荐 TTS 直接输出 16kHz mono PCM16。 |

### packed WebRTC 透明视频输出

远程显示机器或浏览器预览推荐使用该接口。它把 color 和 alpha 打包到同一条视频轨，避免双轨不同步。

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

字段：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `sdp` | string | 必填 | WebRTC offer SDP。 |
| `type` | string | `offer` | SDP 类型。 |
| `sessionid` | string | 默认 alpha session | 目标 session。 |
| `max_width` | int | `0` | 输出最大宽度，`0` 表示不限制。 |
| `max_height` | int | `0` | 输出最大高度，常用 `720`。 |
| `fps` | number | `0` | 输出帧率上限；`0` 表示使用服务端默认。 |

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
| 视频左半 | color 图。 |
| 视频右半 | alpha mask。 |
| 合成 | WebGL/canvas 用右半 alpha 给左半 color 生成透明画面。 |
| 音频 | WebRTC audio track，可播放也可静音。 |

### alpha WebSocket 本机透明输出

LiveTalking 和 overlay 在同一台显示机器时推荐使用，延迟低，不需要 WebRTC 编码。

```http
GET /alpha/ws?sessionid=123456&max_height=720&fps=25&format=bgra
Upgrade: websocket
```

query：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | string | 默认 alpha session | 目标 session。 |
| `max_width` | int | `0` | 输出最大宽度，`0` 不限制。 |
| `max_height` | int | `0` | 输出最大高度，常用 `720`。 |
| `fps` | number | `0` | 输出帧率上限。 |
| `format` | enum | `raw` | `bgra`、`raw/rgba`、`jpeg`、`png`、`webp`。本机 overlay 推荐 `bgra`。 |
| `quality` | int | `80` | `jpeg/webp` 质量，范围 `1-100`。 |

raw/bgra 帧协议：

```text
24 byte little-endian header:
  magic:   4 bytes, 固定 LTAF
  version: uint8, 当前 1
  format:  uint8, 1=RGBA8, 5=BGRA8
  flags:   uint16
  width:   uint32
  height:  uint32
  seq:     uint64

payload:
  width * height * 4 bytes
```

本机音频输出：

```http
GET /alpha/audio?sessionid=123456
Upgrade: websocket
```

`/alpha/audio` 输出 LiveTalking 侧 PCM16 音频。是否播放由 overlay/Web 客户端控制。

### 选择动作状态素材

用于固定或切换当前 session 的动作库。不是音频输入接口。

```http
POST /motion/select
Content-Type: application/json
```

请求：

```json
{
  "sessionid": "123456",
  "kind": "speaking",
  "action_id": "auto"
}
```

字段：

| 字段 | 类型 | 取值 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | string | session ID | 为空时使用默认 alpha session。 |
| `kind` | enum | `speaking` / `idle` | 要设置的状态动作池。 |
| `action_id` | string | `auto`、具体动作 ID、空字符串 | `auto` 使用动作池；具体 ID 固定素材；空字符串回到默认帧。 |

### 伪说话开关

仅用于演示、暖场和联调。生产真实嘴型应使用 `/alpha/input/audio`。

```http
POST /alpha/mouth_motion
Content-Type: application/json
```

打开：

```json
{
  "sessionid": "123456",
  "enabled": true,
  "mode": "random",
  "amplitude": 0.32,
  "mute_output": true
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

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `enabled` | bool | 必填 | 是否启用伪音频驱动。 |
| `mode` | string | `random` | 伪音频模式。 |
| `amplitude` | number | `0.16` | 嘴部运动幅度，范围 `0.01-1.0`。 |
| `mute_output` | bool | `true` | 是否静音输出伪音频。 |

### 查询状态

```http
GET /api/admin/sessions
```

返回包含当前 session、是否说话、fake mouth 状态和动作缓存统计：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessions": [
      {
        "sessionid": "123456",
        "speaking": false,
        "model": "wav2lip",
        "avatar_id": "teacher_avatar",
        "batch_size": 4,
        "fake_mouth_motion": {
          "enabled": false
        },
        "motion_cache": {
          "max_clips": 4,
          "cached_clips": 2,
          "hits": 120,
          "misses": 2
        }
      }
    ]
  }
}
```

### 关闭 session

```http
POST /alpha/close
Content-Type: application/json
```

```json
{
  "sessionid": "123456"
}
```

## ppt-ctrl 接口

`ppt-ctrl` 是 PPT 显示控制服务。当前已经实现 PPT 控制、浏览器叠加页，以及 Selkies/LiveTalking 代理。它还没有实现 `/digital-human/show`、`/digital-human/hide`、`/digital-human/layout`、`/digital-human/status` 这组 REST 窗口管理接口。

职责边界：

| 能力 | 负责模块 |
| --- | --- |
| TTS 合成 | TTS 服务。 |
| 音频流接收 | LiveTalking `/alpha/input/audio`。 |
| 嘴型推理 | LiveTalking。 |
| 生成视频帧 | LiveTalking。 |

### 已实现：浏览器叠加页

```http
GET /classroom-overlay
```

常用 URL：

```text
https://<ppt-ctrl-host>:<https-port>/classroom-overlay?output=webrtc-packed&readonly=1&max_height=720&fps=25&autoconnect=1
```

常用 query：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `output` | `ws` | `webrtc-packed`/`packed` 使用 LiveTalking packed WebRTC；`ws` 使用 `/alpha/ws` 调试链路。 |
| `readonly` | `1` | `1` 时 Selkies iframe 不接收鼠标，页面只操作数字人控制栏。 |
| `max_height` | `720` | 请求 LiveTalking 输出最大高度。 |
| `max_width` | `0` | 请求 LiveTalking 输出最大宽度，`0` 不限制。 |
| `fps` | `25` | 请求输出帧率。 |
| `x/y` | 页面默认 | 数字人初始位置。 |
| `width/height` | `405/720` | 初始显示尺寸；连接后按真实帧比例锁定缩放。 |
| `autoconnect` | `0` | `1` 表示页面加载后自动连接数字人。 |

该页面通过以下代理访问上游，避免跨域和混合协议问题：

| ppt-ctrl 路径 | 上游 | 状态 |
| --- | --- | --- |
| `/selkies`、`/selkies/{path}`、`WS /selkies/websockets` | Selkies 桌面 | 已实现 |
| `/livetalking`、`/livetalking/{path}`、`WS /livetalking/{path}` | LiveTalking | 已实现 |

局域网访问 `/classroom-overlay` 时需要 HTTPS，否则 Selkies 前端会提示需要安全连接。

### 已实现：PPT 控制

`ppt-ctrl` 的 PPT 控制接口见 `gzhu-robot/docs/services/ppt-ctrl/api-spec.md`。数字人接入主要使用：

```http
POST /open
POST /next
POST /prev
POST /goto
POST /close
GET  /status
```

`POST /goto` 请求字段是 `slide`，从 0 开始：

```json
{"slide": 3}
```

### 规划接口：显示数字人 overlay

```http
POST /digital-human/show
Content-Type: application/json
```

状态：**未实现**。这是后续希望 orchestrator 统一控制显示端生命周期时可以补的接口；当前不能作为实际调用入口。

请求：

```json
{
  "livetalking_base_url": "http://127.0.0.1:8050",
  "sessionid": "123456",
  "mode": "webrtc-packed",
  "x": 1200,
  "y": 200,
  "width": 420,
  "height": 720,
  "max_video_width": 0,
  "max_video_height": 720,
  "fps": 25,
  "scale": 1.0,
  "click_through": true,
  "play_audio": false,
  "auto_session": true,
  "close_session_on_exit": false,
  "restart": false
}
```

字段：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `livetalking_base_url` | string | ppt-ctrl 配置 | overlay 要连接的 LiveTalking HTTP 地址。 |
| `sessionid` | string | 空 | 已创建 session；为空时 overlay 可自动创建或复用。 |
| `mode` | enum | 配置项 | `webrtc-packed` 或 `ws`。远程显示用 `webrtc-packed`，同机用 `ws`。 |
| `x` / `y` | int/null | 配置项 | overlay 左上角屏幕坐标。 |
| `width` / `height` | int | 配置项 | overlay 窗口尺寸。 |
| `max_video_width` / `max_video_height` | int | 配置项 | 请求 LiveTalking 输出的最大视频尺寸；`0` 表示不限制。 |
| `fps` | int | 配置项 | 请求显示帧率，常用 `25`。 |
| `scale` | number | 配置项 | overlay 显示缩放。 |
| `click_through` | bool | 配置项 | 鼠标是否穿透到 PPT。 |
| `play_audio` | bool | 配置项 | overlay 是否播放 LiveTalking 输出音频。 |
| `auto_session` | bool | 配置项 | overlay 是否自动创建或复用 LiveTalking session。 |
| `close_session_on_exit` | bool | 配置项 | overlay 退出时是否关闭 LiveTalking session。 |
| `restart` | bool | `false` | 是否强制重启 overlay 进程。 |

响应：

```json
{
  "success": true,
  "enabled": true,
  "visible": true,
  "pid": 12345,
  "livetalking_base_url": "http://127.0.0.1:8050",
  "sessionid": "123456",
  "mode": "webrtc-packed",
  "window": {
    "x": 1200,
    "y": 200,
    "width": 420,
    "height": 720,
    "scale": 1.0
  },
  "video": {
    "max_width": 0,
    "max_height": 720,
    "fps": 25
  },
  "click_through": true,
  "play_audio": false
}
```

### 规划接口：隐藏数字人 overlay

```http
POST /digital-human/hide
Content-Type: application/json
```

状态：**未实现**。

```json
{
  "stop_process": true
}
```

规划语义：`stop_process=true` 表示停止 overlay 进程。当前代码尚未暴露该控制接口。

### 规划接口：调整数字人窗口

```http
POST /digital-human/layout
Content-Type: application/json
```

状态：**未实现**。

```json
{
  "x": 1180,
  "y": 220,
  "width": 460,
  "height": 760,
  "scale": 1.0,
  "click_through": true,
  "play_audio": false
}
```

规划语义：布局参数变化时，`ppt-ctrl` 可以重启 overlay 进程或通过 IPC 通知 overlay 应用新布局。

### 规划接口：查询显示状态

```http
GET /digital-human/status
```

状态：**未实现**。规划响应字段与 `/digital-human/show` 类似，用于判断 overlay 是否正在运行、当前连接哪个 LiveTalking、窗口大小和音频播放开关。

## TTS 任务接口

TTS 服务不是 LiveTalking 的一部分，但生产链路需要它把音频推给 LiveTalking。

推荐请求：

```http
POST /tts/task/start
Content-Type: application/json
```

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

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `task_id` | string | 业务任务 ID，用于日志串联。 |
| `text` | string | 要合成的文本。 |
| `voice_id` | int/string | TTS 音色。 |
| `mode` | string | TTS 模式，例如 `instruct2`。 |
| `prompts` | string | 朗读风格或提示词。 |
| `target_hardware` | string | LiveTalking 音频输入 WebSocket 地址。 |

TTS 端是否本地播放音频由 TTS 服务自身配置决定。正式运行时建议 TTS 只推流，是否出声交给 overlay/WebRTC 显示端统一控制。

## 音频归属

音频当前不接到 `ppt-ctrl`。

```text
TTS 生成音频
  -> 推给 LiveTalking /alpha/input/audio
  -> LiveTalking 用音频驱动嘴型
  -> LiveTalking 同步输出 audio track 或 /alpha/audio
  -> overlay/Web 可选择播放或静音
```

当前推荐链路中，`ppt-ctrl` 提供 `/classroom-overlay` 页面和 `/livetalking` 代理，不直接接收或播放音频。是否播放声音由浏览器叠加页的 WebRTC audio track、容器 overlay 的 `/alpha/audio`，或 TTS/机器人自己的播放端决定。

常用策略：

| 场景 | 设置 |
| --- | --- |
| 现场只让数字人窗口出声 | `play_audio=true`，TTS 端不本地播放。 |
| 已有机器人音箱或别的模块出声 | `play_audio=false`，overlay 只显示画面。 |
| 调试延迟 | 短时间同时打开两个播放端对比，正式运行关闭一个。 |

## 运行资产建议

当前默认建议不启用 packed runtime：

```env
LIVETALKING_PACKED_AVATAR=0
LIVETALKING_PACKED_MOTION=0
LIVETALKING_MOTION_CACHE_CLIPS=4
```

说明：

| 模式 | 磁盘体积 | 启动/切换 | 适合场景 |
| --- | --- | --- | --- |
| PNG 原始素材 | 较小 | 首次加载动作时需要 PNG 解码 | 默认部署。 |
| PNG + 动作缓存 | 较小 | 播放过的动作会缓存，二次切换更稳 | 当前推荐。 |
| packed `.npy` + memmap/ram | 很大 | 减少 PNG 解码，切换更稳 | 只给少数高频动作做专项优化。 |

`memmap` 只是 packed `.npy` 的读取方式，不会让文件变大。文件变大来自 `packed/frames.npy` 和 `packed/faces.npy`。如果部署体积敏感，不要生成 packed 资产，也不要开启 `LIVETALKING_PACKED_*`。
