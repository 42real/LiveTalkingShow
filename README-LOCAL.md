# LiveTalking 本地研发说明

本文用于本地研发、调试、制作 avatar 和使用测试客户端。生产首次部署和日常启动见 [docs/PRODUCTION-DEPLOYMENT.md](docs/PRODUCTION-DEPLOYMENT.md)。

配置优先级：

```text
ENV > .env > config.yaml
```

## 1. 本地最小启动

```bash
cd /path/to/LiveTalking
uv sync --python 3.10 --inexact
cp .env.example .env
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip-demo
./entrypoint.sh
```

检查：

```bash
curl http://127.0.0.1:8050/api/admin/config
curl -X POST http://127.0.0.1:8050/alpha/session \
  -H 'Content-Type: application/json' \
  -d '{"reuse":true}'
```

默认端口：

| 服务 | 端口 |
| --- | --- |
| LiveTalking | `8050` |
| 测试 TTS | `8036` |
| Web 测试页 | `8070` |

## 2. 模型和运行资产

模型下载：

| 命令 | 作用 |
| --- | --- |
| `./scripts/download-models.sh wav2lip-demo` | 下载 Wav2Lip checkpoint 和默认 avatar。 |
| `./scripts/download-models.sh wav2lip` | 只下载 `models/wav2lip.pth`。 |
| `./scripts/download-models.sh s3fd` | 下载制作 Wav2Lip avatar 需要的人脸检测模型。 |
| `./scripts/download-models.sh musetalk` | 下载 MuseTalk、VAE、Whisper、DWPose、FaceParsing 模型。 |
| `./scripts/download-models.sh all` | 下载全部资产。 |

国内网络建议：

```bash
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip-demo
```

资产目录：

```text
models/                 模型 checkpoint
data/avatars/           avatar 运行素材
logs/                   运行日志
tmp/                    临时测试产物
```

这些目录不提交到 Git。

## 3. 配置

`.env` 只放部署最常改的项；稳定策略和底层默认值放 `config.yaml`。

常用 `.env`：

```env
LIVETALKING_HOST=0.0.0.0
LIVETALKING_PORT=8050
LIVETALKING_MODEL=wav2lip
AVATAR_ID=wav2lip_avatar_female_model
LIVETALKING_BATCH_SIZE=4
LIVETALKING_ALPHA_OUTPUT=1
LIVETALKING_TTS=robottts
TTS_SERVER_URL=http://127.0.0.1:8036
ROBOTTTS_MODE=instruct2
```

参数说明：

| 变量 | 取值 | 说明 |
| --- | --- | --- |
| `LIVETALKING_PORT` | `1-65535` | LiveTalking HTTP/WebSocket 端口。 |
| `LIVETALKING_MODEL` | `wav2lip` / `musetalk` / `ultralight` | 数字人后端模型。 |
| `AVATAR_ID` | `data/avatars/` 下目录名 | 当前加载的 avatar。 |
| `LIVETALKING_BATCH_SIZE` | `>=1`，常用 `1-8` | 小一些交互等待更短，大一些吞吐可能更高。 |
| `LIVETALKING_ALPHA_OUTPUT` | bool | 开启 `/alpha/input/audio`、`/alpha/ws`、`/alpha/webrtc/packed_offer`。 |
| `TTS_SERVER_URL` | `http/https` URL | `robottts` 兼容 TTS 服务地址。 |

运行资产优化项通常放 `config.yaml`，需要临时测试时再用 ENV 覆盖：

```env
LIVETALKING_PACKED_AVATAR=0
LIVETALKING_PACKED_MOTION=0
LIVETALKING_MOTION_CACHE_CLIPS=12
LIVETALKING_MOTION_PRELOAD=1
LIVETALKING_MOTION_PRELOAD_CLIPS=12
LIVETALKING_MOTION_PREFETCH=1
```

说明：

| 项 | 效果 |
| --- | --- |
| 动作缓存/预加载/预取 | 减少状态切换时临时解码图片造成的卡顿，内存占用会增加。 |
| packed `.npy` | 把 PNG 帧堆叠为 NumPy 数组，减少 PNG 解码，磁盘体积通常更大。 |
| memmap | `.npy` 按需映射读取，启动快、内存低。 |
| ram | `.npy` 全量读入内存，播放访问最稳。 |

## 4. 测试客户端

测试客户端在 `testclient/`，独立于 LiveTalking 主服务配置。详细说明见 [testclient/README.md](testclient/README.md)。

启动测试 TTS：

```bash
cd /path/to/LiveTalking/testclient
cp .env.example .env
TEST_TTS_PROVIDER=edge ./start-tts.sh
```

启动 Web 测试页：

```bash
./start-web.sh
```

访问：

```text
http://127.0.0.1:8070
```

启动本机透明 overlay：

```bash
./start-overlay.sh
```

测试客户端常用变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `TEST_TTS_PROVIDER` | `edge` | `edge` 或 `bailian`。 |
| `TTS_SERVICE_PORT` | `8036` | 测试 TTS 端口。 |
| `TEST_CLIENT_PORT` | `8070` | Web 测试页端口。 |
| `VITE_LIVETALKING_URL` | `http://127.0.0.1:8050` | 浏览器访问 LiveTalking 的地址。 |
| `VITE_ALPHA_INPUT_WS` | `ws://127.0.0.1:8050/alpha/input/audio` | TTS task 推音频目标。 |
| `VITE_ALPHA_OUTPUT` | `webrtc-packed` | Web 视频预览链路。 |
| `LIVETALKING_SERVER` | `http://127.0.0.1:8050` | overlay 连接的 LiveTalking 地址。 |
| `LIVETALKING_OUTPUT` | `ws` | 本机 overlay 推荐 `ws`，远程显示可用 `webrtc-packed`。 |
| `LIVETALKING_PLAY_AUDIO` | `0` | overlay 是否播放音频；通常关闭，避免重复声音。 |

## 5. 输入和输出

### 5.1 文字驱动

`/alpha/speak` 会让 LiveTalking 调用配置的 TTS，再驱动数字人：

```bash
curl -X POST http://127.0.0.1:8050/alpha/speak \
  -H 'Content-Type: application/json' \
  -d '{
    "text": "你好，我是桌面数字人。",
    "type": "echo",
    "interrupt": true,
    "tts": {
      "voice_id": 0,
      "mode": "instruct2",
      "prompts": "请自然清晰地朗读。"
    }
  }'
```

### 5.2 外部音频流驱动

```text
ws://127.0.0.1:8050/alpha/input/audio?sessionid=<sessionid>&interrupt=1
```

消息顺序：

```text
TEXT   start JSON
BINARY PCM16 mono 16kHz chunk
BINARY PCM16 mono 16kHz chunk
TEXT   end JSON
```

音频过短或 chunk 间隔不稳定，会导致嘴部和 speaking/idle 状态抖动。

### 5.3 透明视频输出

本机 overlay 或 PPT 桌面容器：

```text
GET /alpha/ws?format=rgba&fps=25&max_height=720
```

浏览器预览：

```text
POST /alpha/webrtc/packed_offer
```

完整接口见 [docs/DIGITAL-HUMAN-EXTERNAL-API.md](docs/DIGITAL-HUMAN-EXTERNAL-API.md)。

## 6. avatar 制作

avatar 统一放在：

```text
data/avatars/<avatar_id>/
```

### 6.1 Wav2Lip 基础 avatar

准备模型：

```bash
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh s3fd
```

制作：

```bash
uv run --python .venv/bin/python python -m avatars.wav2lip.genavatar \
  --video_path /path/to/person.png \
  --img_size 256 \
  --avatar_id my_avatar
```

`--video_path` 支持图片、图片目录或视频。透明显示建议输入 RGBA PNG 或已抠图 PNG 序列。

常用参数：

| 参数 | 范围/取值 | 说明 |
| --- | --- | --- |
| `--img_size` | 正整数，Wav2Lip256 常用 `256` | 嘴部推理输入尺寸。 |
| `--pads top bottom left right` | 常用 `-50` 到 `100` | 人脸框边距；下巴缺失增大 `bottom`。 |
| `--nosmooth` | 开关 | 人脸框跟随不准时可试。 |
| `--face_det_batch_size` | 正整数 | OOM 时降到 `8/4/1`。 |

### 6.2 多动作 avatar

一个 avatar 可以包含多个 `idle` 和 `speaking` 原子动作：

```text
data/avatars/<avatar_id>/
  full_imgs/
  face_imgs/
  coords.pkl
  metadata.json
  motion.json
  motions/
    idle/<action_id>/
    speaking/<action_id>/
```

制作、批量 manifest 和动作策略见 [docs/SPEAKING-MOTION-CLIPS.md](docs/SPEAKING-MOTION-CLIPS.md)。

### 6.3 MuseTalk

MuseTalk 依赖更重，质量潜力更高，但是由于生成模糊等原因目前不使用：

```bash
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh musetalk
uv run --python .venv/bin/python pip install -U openmim
uv run --python .venv/bin/python mim install "mmengine" "mmcv" "mmdet" "mmpose"
uv run --python .venv/bin/python python -m avatars.musetalk.genavatar \
  --file /path/to/person.mp4 \
  --avatar_id my_musetalk_avatar \
  --version v15 \
  --bbox_shift 0 \
  --extra_margin 10 \
  --parsing_mode jaw
```

## 7. 排障

| 现象 | 处理 |
| --- | --- |
| 服务起不来 | 确认 `.venv` 存在，`models/wav2lip.pth` 已下载，端口未被占用。 |
| Web/overlay 连不上 | 检查 `LIVETALKING_PORT`、`VITE_LIVETALKING_URL`、`LIVETALKING_SERVER`。 |
| 没有透明视频 | 确认 `LIVETALKING_ALPHA_OUTPUT=1`。 |
| 声音重复 | 只保留一个播放端，通常关闭 overlay/Web 播放。 |
| 嘴部抖动 | TTS 推流要持续稳定，避免非常短的音频片段反复 start/end。 |
| 动作切换卡顿 | 开启动作缓存、预加载和预取，或减少动作素材分辨率。 |
| 人脸贴回不准 | Wav2Lip 调 `--pads`、`--nosmooth`；MuseTalk 调 `--bbox_shift`、`--extra_margin`。 |

更多生产链路排障见 [docs/PRODUCTION-DEPLOYMENT.md#6-日志和排障](docs/PRODUCTION-DEPLOYMENT.md#6-日志和排障)。
