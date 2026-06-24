# LiveTalking

LiveTalking 是实时数字人服务：接收文字或 PCM 音频流，驱动 avatar 生成说话画面，并输出给 Web、overlay 或 PPT 桌面容器显示。

当前生产主链路：

```text
robottts / tts-seed 兼容 TTS
  -> LiveTalking /alpha/input/audio
  -> LiveTalking /alpha/ws 透明视频帧
  -> ppt-ctrl 桌面容器内 overlay
  -> Selkies 远程桌面显示 PPT + 数字人
```

## 先看哪份文档

| 文档 | 用途 |
| --- | --- |
| [docs/PRODUCTION-DEPLOYMENT.md](docs/PRODUCTION-DEPLOYMENT.md) | 首次部署、日常启动、端口修改、PPT 桌面容器接入和排障。 |
| [README-LOCAL.md](README-LOCAL.md) | 本地研发、模型下载、avatar 制作、测试客户端入口。 |
| [docs/DIGITAL-HUMAN-EXTERNAL-API.md](docs/DIGITAL-HUMAN-EXTERNAL-API.md) | 外部模块接入 LiveTalking、TTS、overlay 时需要的接口。 |
| [docs/SPEAKING-MOTION-CLIPS.md](docs/SPEAKING-MOTION-CLIPS.md) | 多动作 avatar 的素材要求、制作命令和动作配置。 |
| [testclient/README.md](testclient/README.md) | 独立测试 TTS、Web 测试页和本机 overlay。 |

## 最小本地启动

```bash
cd /path/to/LiveTalking
uv sync --python 3.10 --inexact
cp .env.example .env
HF_ENDPOINT=https://hf-mirror.com ./scripts/download-models.sh wav2lip-demo
./entrypoint.sh
```

本地测试 TTS 和 Web 页：

```bash
cd /path/to/LiveTalking/testclient
cp .env.example .env
./start-tts.sh
./start-web.sh
```

默认端口：

| 服务 | 端口 |
| --- | --- |
| LiveTalking | `8050` |
| 测试 TTS | `8036` |
| Web 测试页 | `8070` |

## 核心能力

- `wav2lip`、`musetalk`、`ultralight` avatar 运行。
- 外部 TTS 通过 `/alpha/input/audio` 推 PCM 音频流驱动嘴型。
- `/alpha/ws` 输出 RGBA 透明视频帧，用于桌面 overlay。
- `/alpha/webrtc/packed_offer` 输出 packed alpha WebRTC，用于浏览器预览。
- 支持 avatar-local 多动作格式，按 `idle`、`speaking` 状态轮换动作。

## 资产边界

代码进 Git；运行资产和本机配置不提交：

```text
models/*
data/avatars/*
.env
logs/
tmp/
testclient/**/node_modules/
```
