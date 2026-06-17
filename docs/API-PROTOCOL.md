# LiveTalking 接口协议

本文档描述当前仓库实际暴露的 HTTP、WebSocket 和 WebRTC 接口。服务端使用 `aiohttp.web`；接口风格接近 REST，媒体输入输出主要通过 WebSocket 和 WebRTC 完成。

默认地址：

```text
LiveTalking        http://127.0.0.1:8050
测试 TTS 服务      http://127.0.0.1:8036
```

LiveTalking JSON 成功响应通常为：

```json
{"code": 0, "msg": "ok", "data": {}}
```

LiveTalking JSON 错误响应通常为：

```json
{"code": -1, "msg": "error message"}
```

注意：

- 多数业务错误仍返回 HTTP 200，需要检查 JSON 里的 `code`。
- WebRTC SDP offer 参数错误可能返回 HTTP 400。
- `testclient/backend` 的测试 TTS 服务使用 `success`、`state`、`error` 等字段，见“测试 TTS 协议”。

## 推荐接入链路

### 外部 TTS 音频驱动数字人

适合接 `robot-tts`、`tts-seed` 或其他独立 TTS 服务。TTS 负责合成音频，LiveTalking 只接收 PCM 音频并驱动嘴型。

```text
控制端 -> POST /alpha/session
显示端 -> POST /alpha/webrtc/packed_offer 或 WS /alpha/ws
TTS    -> WS /alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

TTS 推流目标示例：

```text
ws://127.0.0.1:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

### LiveTalking 内部文字转语音

适合快速测试文字朗读。LiveTalking 收到文本后调用配置的 `robottts` 兼容服务。

```text
控制端 -> POST /alpha/speak
LiveTalking -> WS /tts/ws
TTS -> binary PCM16 chunks
LiveTalking -> 视频/音频输出
```

### 显示输出选择

| 场景 | 推荐接口 | 说明 |
| --- | --- | --- |
| 本机 Electron overlay | `GET /alpha/ws` + `GET /alpha/audio` | 直接收 alpha 帧和 PCM，适合本机窗口叠加。 |
| 浏览器或远程透明显示 | `POST /alpha/webrtc/packed_offer` | 单视频轨打包 color/alpha，当前远程透明显示主接口。 |
| 普通不透明 WebRTC | `POST /offer` | 兼容原始 LiveTalking WebRTC 输出。 |
| 透明双轨调试 | `POST /alpha/webrtc/offer` | color 和 alpha 分两条视频轨，调试用。 |

## 接口总览

### LiveTalking 主服务

| 方法 | 路径 | 类型 | 作用 |
| --- | --- | --- | --- |
| `POST` | `/alpha/session` | JSON | 创建或复用 alpha session。 |
| `POST` | `/alpha/close` | JSON | 关闭默认或指定 alpha session。 |
| `POST` | `/alpha/speak` | JSON | 输入文字，由 LiveTalking 调 TTS 后驱动数字人。 |
| `GET` / `POST` | `/alpha/mouth_motion` | JSON | 用伪音频控制数字人持续动嘴。 |
| `GET` | `/alpha/input/audio` | WebSocket JSON + binary | 接收外部 TTS 推来的 PCM 音频。 |
| `POST` | `/alpha/webrtc/packed_offer` | WebRTC JSON | packed 单视频轨透明输出。 |
| `POST` | `/alpha/webrtc/offer` | WebRTC JSON | color/alpha 双视频轨透明输出。 |
| `POST` | `/offer` | WebRTC JSON | 普通不透明 WebRTC 输出。 |
| `GET` | `/alpha/ws` | WebSocket binary | 输出带 alpha 的视频帧。 |
| `GET` | `/alpha/audio` | WebSocket binary | 输出 LiveTalking 侧 PCM16 音频。 |
| `POST` | `/interrupt_talk` | JSON | 打断指定 session。 |
| `POST` | `/is_speaking` | JSON | 查询指定 session 是否正在说话。 |
| `GET` / `POST` | `/alpha/tuning` | JSON | 查询或更新 Wav2Lip 运行时贴回区域参数。 |
| `GET` | `/api/admin/config` | JSON | 查看启动配置。 |
| `GET` | `/api/admin/sessions` | JSON | 查看活跃 session。 |

### 动作和 avatar 制作

| 方法 | 路径 | 类型 | 作用 |
| --- | --- | --- | --- |
| `GET` | `/motion/clips` | JSON | 查询说话动作或静息动作素材。 |
| `POST` | `/motion/select` | JSON | 选择当前 session 使用的动作素材。 |
| `POST` | `/motion/plan` | JSON | 根据文本生成动作编排计划。 |
| `POST` | `/motion/source/upload` | multipart | 上传动作素材源视频。 |
| `POST` | `/motion/source/probe` | JSON | 读取源视频时长、帧率和预览地址。 |
| `POST` | `/motion/source/detect` | JSON | 检测源视频或图片目录首帧人脸框。 |
| `GET` | `/motion/source/video` | file | 预览允许目录内的源视频。 |
| `POST` | `/motion/clips/create` | JSON | 从源视频或图片目录生成动作素材。 |
| `POST` | `/motion/clips/update` | JSON | 修改动作素材元信息。 |
| `POST` | `/motion/clips/delete` | JSON | 删除动作素材。 |
| `POST` | `/api/avatar/task` | JSON/multipart | 创建 avatar 制作任务。 |
| `GET` | `/api/avatar/task/{task_id}` | JSON | 查询 avatar 任务。 |
| `DELETE` | `/api/avatar/task/{task_id}` | JSON | 删除 pending 状态的 avatar 任务。 |
| `GET` | `/api/avatar/tasks` | JSON | 列出 avatar 任务。 |

### 兼容接口

| 方法 | 路径 | 类型 | 作用 |
| --- | --- | --- | --- |
| `POST` | `/human` | JSON | legacy 文本输入，需要已有 session。 |
| `POST` | `/humanaudio` | multipart | legacy 音频文件输入，需要已有 session。 |
| `POST` | `/set_audiotype` | JSON | 设置自定义动作状态。 |
| `POST` | `/record` | JSON | 开始或结束录制。 |
| `GET` | `/record/{sessionid}` | file | 下载录制 MP4。 |
| `POST` | `/close_session` | JSON | 关闭指定 session。 |

## Session

### 创建或复用 alpha session

```http
POST /alpha/session
Content-Type: application/json
```

请求：

```json
{
  "reuse": true,
  "sessionid": "",
  "session": {
    "avatar": "teacher_avatar",
    "refaudio": "",
    "reftext": "",
    "custom_config": ""
  }
}
```

字段：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `reuse` | `true` | 复用默认 alpha session；`false` 新建 session。 |
| `sessionid` | 空 | 指定 session ID；为空时自动生成或复用默认值。 |
| `session.avatar` | 启动配置 `AVATAR_ID` | avatar 目录名，对应 `data/avatars/<avatar>`。 |
| `session.refaudio` | 空 | 兼容旧音色字段。 |
| `session.reftext` | 空 | 兼容旧提示文本字段。 |
| `session.custom_config` | 空 | 自定义动作配置 JSON 字符串。 |

`avatar`、`refaudio`、`reftext`、`custom_config` 也可以直接放在请求顶层。

返回：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessionid": "123456"
  }
}
```

### 关闭 alpha session

```http
POST /alpha/close
Content-Type: application/json
```

```json
{"sessionid": "123456"}
```

`sessionid` 为空时关闭默认 alpha session。

## 输入：文字驱动

```http
POST /alpha/speak
Content-Type: application/json
```

请求：

```json
{
  "sessionid": "123456",
  "text": "你好，我是桌面数字人。",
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

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `sessionid` | 默认 alpha session | 目标 session。 |
| `text` | 必填 | 要朗读的文本。 |
| `type` | `echo` | `echo` 直接朗读；`chat` 调 `llm_response` 后朗读。 |
| `interrupt` | `true` | 是否先打断当前朗读。 |
| `tts.voice_id` | `0` | TTS 音色 ID。 |
| `tts.mode` | `ROBOTTTS_MODE` | TTS 模式，例如 `instruct2`。 |
| `tts.prompts` | 空 | TTS 指令或提示词。 |
| `tts.ref_file` | 可选 | 兼容字段，会映射到音色。 |
| `tts.ref_text` | 可选 | 兼容字段，会映射到提示词。 |

返回：

```json
{"code": 0, "msg": "ok", "data": {"sessionid": "123456"}}
```

## 输入：外部音频流驱动

```http
GET /alpha/input/audio?sessionid=123456&interrupt=1
Upgrade: websocket
```

query：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `sessionid` | 默认 alpha session | 目标 session。 |
| `interrupt` | `1` | `1` 表示收到 start 时打断当前朗读；`0` 表示不断。 |

WebSocket 流程：

```text
TTS -> LiveTalking  TEXT   {"type":"start", ...}
LiveTalking -> TTS  TEXT   {"type":"started", ...}
TTS -> LiveTalking  BINARY PCM chunks
TTS -> LiveTalking  TEXT   {"type":"end", ...}
LiveTalking closes websocket
```

start 消息：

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

字段：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `type` | 必填 | `start` / `end` / `error`。 |
| `task_id` | 空 | 外部 TTS 任务 ID，用于日志定位。 |
| `text` | 空 | 当前音频对应文本，用于状态事件。 |
| `sample_rate` | `16000` | 输入 PCM 采样率；不等于 avatar 采样率时会重采样。 |
| `channels` | `1` | 通道数；多通道时取第一个通道。 |
| `sample_width` | `2` | 每个采样字节数；`2` 表示 signed 16-bit。 |

started 响应：

```json
{"type": "started", "task_id": "demo-001", "sessionid": "123456"}
```

binary 音频：

```text
PCM little-endian，推荐 16000 Hz / mono / signed 16-bit
```

end 消息：

```json
{"type": "end", "task_id": "demo-001", "reason": "completed"}
```

常见错误：

```json
{"type": "error", "code": "InvalidRequest", "message": "message must be JSON"}
{"type": "error", "code": "NotFound", "message": "session not found"}
{"type": "error", "code": "InvalidState", "message": "binary audio received before start"}
```

## 输入：伪音频动嘴

用于在没有真实 TTS 音频时让数字人持续动嘴。该接口向 avatar 内部喂入伪 PCM，嘴型仍走原模型推理；默认输出端只收到静音，不播放伪音频声音。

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

字段：

| 字段 | 默认 | 范围/取值 | 说明 |
| --- | --- | --- | --- |
| `sessionid` | 默认 alpha session | string | 目标 session。 |
| `enabled` | 必填 | bool | 开启或关闭。 |
| `mode` | `random` | `random` / `sine` / `noise` | 伪音频形态。 |
| `amplitude` | `0.16` | `0.01-1.0` | 嘴部运动幅度。 |
| `mute_output` | `true` | bool | 输出端是否静音伪音频。 |
| `pause_on_real_audio` | `true` | bool | 真实音频到来时是否暂停伪音频。 |
| `idle_timeout` | `0.35` | `0-5.0` 秒 | 真实音频结束后恢复伪音频的等待时间。 |
| `max_queue_chunks` | `1` | `1-20` | 伪音频最多排队 chunk 数。 |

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

## 输出：WebRTC

### packed alpha WebRTC

远程透明显示优先使用该接口。它只需要一个视频轨：画面左半边是 color，右半边是 alpha mask。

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

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `sdp` | 必填 | 浏览器或客户端创建的 SDP offer。 |
| `type` | 必填 | 固定为 `offer`。 |
| `sessionid` | 默认 alpha session | 指定已有 alpha session；为空时创建或复用默认 alpha session。 |
| `max_width` | `0` | 透明逻辑画面的最大宽度，`0` 不限制。 |
| `max_height` | `0` | 透明逻辑画面的最大高度，`0` 不限制。 |
| `fps` | `0` | 输出帧率上限，`0` 不限制；只在低于 avatar 原始 FPS 时抽帧。 |

客户端 transceiver 顺序：

```text
audio recvonly
video recvonly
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

packed 视频尺寸示例：

```text
透明逻辑画面 1080x1920 -> packed 视频轨 2160x1920
透明逻辑画面 405x720   -> packed 视频轨 810x720
```

### 双轨 alpha WebRTC

调试用接口，color 和 alpha 分成两条视频轨。

```http
POST /alpha/webrtc/offer
Content-Type: application/json
```

请求：

```json
{"sdp": "v=0...", "type": "offer"}
```

客户端 transceiver 顺序：

```text
audio recvonly
video recvonly  color
video recvonly  alpha mask
```

返回：

```json
{
  "sdp": "v=0...",
  "type": "answer",
  "sessionid": "123456",
  "tracks": {
    "audio": "audio",
    "color": "video-0",
    "alpha": "video-1"
  }
}
```

### 普通 WebRTC

原始不透明音视频输出。

```http
POST /offer
Content-Type: application/json
```

请求：

```json
{
  "sdp": "v=0...",
  "type": "offer",
  "avatar": "optional_avatar",
  "refaudio": "",
  "reftext": "",
  "custom_config": ""
}
```

返回：

```json
{"sdp": "v=0...", "type": "answer", "sessionid": "123456"}
```

## 输出：alpha WebSocket

```text
GET /alpha/ws?max_height=720&fps=25&format=bgra&quality=80
GET /alpha/audio
```

`/alpha/ws` query：

| 参数 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `max_width` | `0-4096` | `0` | 当前客户端最大宽度，`0` 不限制。 |
| `max_height` | `0-4096` | `0` | 当前客户端最大高度，`0` 不限制。 |
| `fps` | `0-60` | `0` | 当前客户端帧率限制，`0` 不限制。 |
| `format` / `frame_format` | `raw` / `rgba` / `bgra` / `jpeg` / `jpg` / `png` / `webp` | `raw` | 视频帧编码。 |
| `quality` | `1-100` | `80` | `jpeg` / `webp` 质量。 |

每条视频 binary message：

```text
24 byte little-endian header + payload
```

header：

| 字节 | 类型 | 含义 |
| --- | --- | --- |
| `0-3` | `char[4]` | `LTAF` |
| `4` | `uint8` | version，当前 `1` |
| `5` | `uint8` | `1=raw RGBA8`，`2=JPEG`，`3=PNG`，`4=WebP`，`5=raw BGRA8` |
| `6-7` | `uint16` | flags，当前 `0` |
| `8-11` | `uint32` | width |
| `12-15` | `uint32` | height |
| `16-23` | `uint64` | seq |

payload：

| format | payload |
| --- | --- |
| `raw` / `rgba` / `rgba8` | `RGBA8`，每像素 `R,G,B,A` 4 字节。 |
| `bgra` / `bgra8` | `BGRA8`，每像素 `B,G,R,A` 4 字节。 |
| `jpeg` / `jpg` | JPEG 图片字节，不保留透明。 |
| `png` | PNG 图片字节，可保留透明。 |
| `webp` | WebP 图片字节，可保留透明。 |

`/alpha/audio` 输出：

```text
WebSocket binary PCM16 chunks，16000 Hz mono
```

## 状态、控制和管理

打断：

```http
POST /interrupt_talk
Content-Type: application/json
```

```json
{"sessionid": "123456"}
```

查询说话状态：

```http
POST /is_speaking
Content-Type: application/json
```

```json
{"sessionid": "123456"}
```

返回：

```json
{"code": 0, "msg": "ok", "data": true}
```

关闭指定 session：

```http
POST /close_session
Content-Type: application/json
```

```json
{"sessionid": "123456"}
```

查看配置和 session：

```text
GET /api/admin/config
GET /api/admin/sessions
```

`/api/admin/sessions` 返回每个 session 的 `sessionid`、`speaking`、`recording`、`model`、`avatar_id`、`transport`、`batch_size`、`customopt` 等字段。

## Wav2Lip 运行时调优

仅 Wav2Lip avatar 支持运行时调优。其他模型会返回 `"current avatar does not support tuning"`。

```http
GET /alpha/tuning?sessionid=123456
POST /alpha/tuning
Content-Type: application/json
```

POST body：

```json
{
  "sessionid": "123456",
  "pads": [0, 10, 0, 0]
}
```

字段：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `sessionid` | 默认 alpha session | 目标 session。 |
| `pads` | 无 | 四值数组 `[top, bottom, left, right]`。 |
| `top` / `bottom` / `left` / `right` | `0` | 四边独立值，优先级低于 `pads`。 |

返回示例：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "sessionid": "123456",
    "pads": [0, 10, 0, 0],
    "source_width": 405,
    "source_height": 720,
    "base_bbox": {"x1": 120, "y1": 180, "x2": 220, "y2": 280},
    "padded_bbox": {"x1": 120, "y1": 180, "x2": 220, "y2": 290}
  }
}
```

## 动作素材接口

动作素材用于让 avatar 在说话和静息状态播放不同动作。新版 avatar-local 格式把动作配置放在 avatar 目录内：

```text
data/avatars/<avatar_id>/motion.json
data/avatars/<avatar_id>/motions/speaking/<action_id>/
data/avatars/<avatar_id>/motions/idle/<action_id>/
```

每个动作目录本身是一段可复用 avatar 片段，至少包含 `full_imgs/`、`face_imgs/`、`coords.pkl` 和 `metadata.json`。

### 查询素材

```http
GET /motion/clips?sessionid=123456&kind=speaking&reload=1
```

query：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `sessionid` | 默认 alpha session | 目标 session；存在 session 时返回当前加载的素材。 |
| `kind` | `speaking` | `speaking` 或 `idle`。 |
| `avatar_id` | 启动配置 | 没有 session 时从磁盘列出指定 avatar 的素材。 |
| `reload` | `0` | `1` 表示让当前 session 重新从磁盘读取素材。 |
| `out_root` | 空 | 兼容旧外置目录，通常不用传。 |

素材字段包含 `action_id`、`display_name`、`kind`、`fps`、`frame_count`、`img_size`、`pads`、`tags`、`best_for`、`play_mode`、`can_reverse`、`weight`、`min_cycles`、`max_cycles`、`switch_at_boundary`、`enabled`、`current`、`selected`、`pool_selected` 等。

### 选择素材

```http
POST /motion/select
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "kind": "speaking",
  "action_id": "lecture_explain"
}
```

`action_id` 支持：

| 取值 | 效果 |
| --- | --- |
| 具体 ID | 固定使用指定动作素材。 |
| `auto` / `pool` / `all` / `*` | 使用自动素材池。 |
| 空字符串 / `default` / `none` / `null` | 清空选择，回到默认素材。 |

### 上传、探测和预览源视频

上传：

```http
POST /motion/source/upload
Content-Type: multipart/form-data
```

表单字段：

| 字段 | 说明 |
| --- | --- |
| `file` | 视频文件，支持 `.mp4`、`.mov`、`.webm`、`.mkv`、`.avi`。 |

探测：

```http
POST /motion/source/probe
Content-Type: application/json
```

```json
{"source": "/abs/path/to/source.mp4", "ffmpeg_path": "ffmpeg"}
```

返回包含 `duration`、`fps`、`width`、`height`、`frame_count`、`video_url`。

预览：

```text
GET /motion/source/video?source=/abs/path/to/source.mp4
```

该接口只返回允许目录内的视频文件。

### 检测首帧人脸框

```http
POST /motion/source/detect
Content-Type: application/json
```

```json
{
  "source": "/abs/path/to/source.mp4",
  "time": 0,
  "pads": [0, 10, 0, 0],
  "chroma_key": false
}
```

`source` 可以是允许目录内的视频文件或图片目录。返回包含 `base_box`、`padded_box`、`width`、`height`、`image`。`image` 是预览图 data URL。

### 生成动作素材

```http
POST /motion/clips/create
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "avatar_id": "teacher_avatar",
  "kind": "speaking",
  "source": "/abs/path/to/source.mp4",
  "action_id": "lecture_explain",
  "display_name": "普通讲解",
  "start": 0,
  "end": 4,
  "fps": 25,
  "img_size": 256,
  "pads": [0, 10, 0, 0],
  "face_det_batch_size": 8,
  "fixed_face_box": [120, 180, 220, 290],
  "use_fixed_face_box": false,
  "max_frames": 0,
  "tags": "speaking,teaching",
  "best_for": "讲解知识点",
  "play_mode": "forward",
  "can_reverse": false,
  "weight": 3,
  "min_cycles": 1,
  "max_cycles": 1,
  "switch_at_boundary": true,
  "enabled": true,
  "use_ffmpeg_cut": true,
  "nosmooth": false,
  "no_loop": false,
  "overwrite": false
}
```

关键字段：

| 字段 | 默认 | 范围或取值 | 说明 |
| --- | --- | --- | --- |
| `avatar_id` | 必填 | 简单目录名 | 写入 `data/avatars/<avatar_id>/motions/...`。 |
| `kind` | `speaking` | `speaking` / `idle` | 动作状态。 |
| `source` | 必填 | 允许目录内视频或图片目录 | 源素材。 |
| `action_id` | 必填 | 字母、数字、`_`、`-` | 原子动作 ID。 |
| `start` / `end` | `0` / 空 | 秒 | 从源视频截取的时间范围；`end` 为空表示到结尾。 |
| `fps` | `25` | 正数 | 生成帧率，建议与素材原始帧率一致。 |
| `img_size` | `256` | 通常 `96-512` | Wav2Lip 人脸裁剪尺寸。 |
| `pads` | `[0,10,0,0]` | 四个整数 | 人脸框边距 `[top,bottom,left,right]`。 |
| `face_det_batch_size` | `8` | 正整数 | 人脸检测 batch，显存不足时调小。 |
| `fixed_face_box` | 空 | 四个整数 | 固定贴回框 `[x1,y1,x2,y2]`。 |
| `use_fixed_face_box` | `false` | bool | 没传固定框时，根据首帧检测结果自动固定。 |
| `max_frames` | `0` | `0+` | `0` 表示不限制。 |
| `play_mode` | 状态默认值 | `forward` / `pingpong` / `reverse` / `random_direction` | 单个素材的播放方向。 |
| `can_reverse` | `false` | bool | `reverse` 和 `random_direction` 是否允许倒放。 |
| `weight` | `1.0` | `0-1000` | 自动素材池权重。 |
| `min_cycles` / `max_cycles` | `1` | `1-100` | 选中素材后最少/最多循环次数。 |
| `switch_at_boundary` | `true` | bool | 状态变化时是否等当前原子动作边界再切。 |
| `enabled` | `true` | bool | 是否加入自动素材池。 |
| `use_ffmpeg_cut` | `false` | bool | 是否先用 ffmpeg 截取源视频。 |
| `nosmooth` | `false` | bool | 是否关闭检测框平滑。 |
| `no_loop` | `false` | bool | 生成素材时是否不做首尾循环处理。 |
| `overwrite` | `false` | bool | 是否覆盖同名素材。 |

说明：

- 默认写入 avatar-local 目录，并自动创建或更新 `data/avatars/<avatar_id>/motion.json`。
- 显式传 `out_root=data/speaking_actions` 或 `out_root=data/idle_actions` 时写入旧版外置目录。
- `strategy` 决定自动素材池如何选择下一段素材，不控制播放方向。若素材 `play_mode=pingpong`，即使策略是 `weighted_no_repeat` 也会正放再倒放。
- 如果请求带有效 `sessionid`，生成后会让该 session 重新加载对应素材。

### 修改或删除素材

修改：

```http
POST /motion/clips/update
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "kind": "speaking",
  "avatar_id": "teacher_avatar",
  "action_id": "lecture_explain",
  "next_action_id": "lecture_explain_01",
  "display_name": "普通讲解",
  "best_for": "讲解知识点",
  "tags": "speaking,teaching",
  "play_mode": "forward",
  "can_reverse": false,
  "weight": 3,
  "min_cycles": 1,
  "max_cycles": 1,
  "switch_at_boundary": true,
  "enabled": true
}
```

该接口只修改目录名和 `metadata.json`，不会重新生成帧。avatar-local 素材会同步更新 `motion.json`。

删除：

```http
POST /motion/clips/delete
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "kind": "speaking",
  "avatar_id": "teacher_avatar",
  "action_id": "lecture_explain"
}
```

### 动作编排

```http
POST /motion/plan
Content-Type: application/json
```

```json
{
  "sessionid": "123456",
  "avatar_id": "teacher_avatar",
  "text": "今天讲一元二次方程。",
  "max_segments": 6,
  "use_llm": true
}
```

如果配置了 `MOTION_LLM_API_KEY`、`MOTION_LLM_BASE_URL` 和 `MOTION_LLM_MODEL`，服务会调用大模型生成动作计划；否则使用规则兜底。

安全限制：

- `source` 只能指向允许目录内的文件，默认允许 `tmp/uploaded_sources` 和 `data`。
- 可以用 `MOTION_ALLOWED_SOURCE_DIRS` 调整允许目录，多个目录使用系统路径分隔符。
- 上传文件大小默认不超过 `MOTION_UPLOAD_MAX_BYTES=536870912`。
- `ffmpeg` 和 `ffprobe` 默认从 `PATH` 查找，也可以用 `FFMPEG_PATH`、`FFPROBE_PATH` 或请求参数指定。
- `action_id`、`avatar_id` 只能是简单目录名，不能包含路径分隔符或 `..`。

## Avatar 制作任务

创建：

```http
POST /api/avatar/task
Content-Type: application/json
```

```json
{
  "model": "wav2lip",
  "avatar_id": "my_avatar",
  "video_path": "/path/to/input.mp4",
  "img_size": 256,
  "pads": "0 10 0 0",
  "nosmooth": false,
  "face_det_batch_size": 16
}
```

上传视频时使用 `multipart/form-data`，文件字段为 `video_file`。

字段：

| 字段 | 说明 |
| --- | --- |
| `model` | 当前任务管理支持 `wav2lip` / `musetalk`。 |
| `avatar_id` | 输出目录名。 |
| `video_path` | 本地路径；相对路径会拼到 `./data/avatars/` 下。 |
| `video_file` | multipart 上传文件，保存到 `./data/tmp/`。 |
| `img_size` | Wav2Lip 裁剪尺寸，默认 `256`。 |
| `pads` | Wav2Lip 人脸框边距，顺序 `top bottom left right`，默认 `0 10 0 0`。 |
| `nosmooth` | Wav2Lip 是否关闭检测框平滑，默认 `false`。 |
| `face_det_batch_size` | Wav2Lip 人脸检测 batch，默认 `16`。 |
| `bbox_shift` | MuseTalk 人脸框偏移，默认 `0`。 |
| `extra_margin` | MuseTalk mask 额外边距，默认 `10`。 |
| `parsing_mode` | MuseTalk mask 模式，默认 `jaw`。 |
| `version` | MuseTalk 版本，默认 `v15`。 |
| `task_id` | 可选，自定义任务 ID。 |
| `notifyurl` | 可选，任务状态通知 URL。 |

返回：

```json
{"code": 0, "msg": "ok", "data": {"task_id": "task-id"}}
```

查询和删除：

```text
GET /api/avatar/task/{task_id}
GET /api/avatar/tasks
DELETE /api/avatar/task/{task_id}
```

任务状态：

```text
pending -> running -> completed / failed
```

只有 `pending` 状态任务可删除。

## 测试 TTS 协议

这是 `testclient/backend` 提供的 robottts 兼容测试协议。生产接真实 `robot-tts` 或 `tts-seed` 时，推荐至少兼容 `/tts/ws` 或 `/tts/task/start` 到 `/alpha/input/audio` 的推流方式。

| 方法 | 路径 | 类型 | 作用 |
| --- | --- | --- | --- |
| `GET` | `/health` | JSON | 健康检查和音频格式。 |
| `GET` | `/tts/voices` | JSON | 音色列表。 |
| `POST` | `/tts` | JSON | 一次性合成 wav，测试用。 |
| `GET` | `/tts/ws` | WebSocket JSON + binary | LiveTalking 内部流式 TTS。 |
| `POST` | `/tts/task/create` | JSON | 创建外部推流任务。 |
| `POST` | `/tts/task/submit` | JSON | 提交任务文本并开始推流。 |
| `POST` | `/tts/task/start` | JSON | 创建并提交任务。 |
| `POST` | `/tts/task/cancel` | JSON | 取消任务。 |
| `GET` | `/tts/task/status?task_id=...` | JSON | 查询任务。 |

`GET /health`：

```json
{
  "status": "ok",
  "sample_rate": 16000,
  "channels": 1,
  "sample_width": 2,
  "format": "pcm",
  "provider": "edge"
}
```

`GET /tts/voices`：

```json
{
  "voices": [
    {"id": 0, "name": "zh-CN-XiaoxiaoNeural", "description": "zh-CN-XiaoxiaoNeural"}
  ]
}
```

`POST /tts`：

```json
{
  "text": "你好",
  "voice_id": 0,
  "mode": "instruct2",
  "prompts": "请自然清晰地朗读。",
  "output_path": "/tmp/robottts-output.wav"
}
```

返回：

```json
{"success": true, "audio_path": "/tmp/robottts-output.wav", "duration": 1.23}
```

`WS /tts/ws` 流程：

```text
LiveTalking -> TTS  TEXT   {"action":"start","voice_id":0,"mode":"instruct2","prompts":"..."}
TTS -> LiveTalking  TEXT   {"action":"started"}
LiveTalking -> TTS  TEXT   {"action":"text","text":"你好"}
TTS -> LiveTalking  BINARY PCM16 chunks
TTS -> LiveTalking  TEXT   {"action":"result","type":"final","meta":{...}}
LiveTalking -> TTS  TEXT   {"action":"end"}
```

`POST /tts/task/start` 等价于 create + submit：

```json
{
  "task_id": "demo-001",
  "text": "这段话由 TTS 生成音频，再推给 LiveTalking。",
  "voice_id": 0,
  "mode": "instruct2",
  "prompts": "请自然清晰地朗读。",
  "target_hardware": "ws://127.0.0.1:8050/alpha/input/audio?sessionid=123456&interrupt=1"
}
```

返回：

```json
{"success": true, "task_id": "demo-001", "state": "submitted"}
```

查询：

```text
GET /tts/task/status?task_id=demo-001
```

返回：

```json
{"task_id": "demo-001", "state": "done", "owns_active_slot": false}
```

取消：

```http
POST /tts/task/cancel
Content-Type: application/json
```

```json
{"task_id": "demo-001"}
```

## Legacy 输入和录制

`POST /human` 需要已有 session：

```json
{
  "sessionid": "123456",
  "type": "echo",
  "text": "你好",
  "interrupt": true,
  "tts": {"voice_id": 0}
}
```

`POST /humanaudio` 使用 `multipart/form-data`：

| 字段 | 说明 |
| --- | --- |
| `sessionid` | 已存在 session。 |
| `file` | 音频文件内容。 |

设置自定义状态：

```http
POST /set_audiotype
Content-Type: application/json
```

```json
{"sessionid": "123456", "audiotype": 1}
```

录制：

```http
POST /record
Content-Type: application/json
```

```json
{"sessionid": "123456", "type": "start_record"}
```

```json
{"sessionid": "123456", "type": "end_record"}
```

下载：

```text
GET /record/{sessionid}
```

## 代码位置

| 功能 | 文件 |
| --- | --- |
| 主服务启动 | `app.py` |
| HTTP/alpha 路由 | `server/routes.py` |
| WebRTC 路由 | `server/rtc_manager.py` |
| alpha WebSocket 输出 | `server/alpha_stream.py` |
| WebRTC track 实现 | `server/webrtc.py`、`server/alpha_webrtc.py` |
| session 管理 | `server/session_manager.py` |
| avatar 任务路由 | `server/avatar_routes.py` |
| avatar 任务执行 | `server/task_manager.py` |
| robottts 插件 | `tts/robottts.py` |
| 测试 TTS 服务 | `testclient/backend/robottts_test_server.py` |
| Web 测试页 | `testclient/web/src/main.jsx` |
| Electron overlay | `testclient/overlay/` |

`/` 路径会 serve `web/` 目录下的静态文件，例如 `index.html`、`dashboard.html` 等前端测试页面。
