# g1_media_bridge 接口文档（面向工控机 B 侧）

- 协议版本：v1
- 服务：机器人侧 `g1_media_bridge`（位于 `ROS2_G1_Real_Robot` 仓库 `integration/g1_media_bridge/`）
- 对接方向：工控机 B（`G1_Intelligence`）作为客户端 → 机器人侧 A 作为服务端
- 范围：**仅相机预览、麦克风 PCM 拉流、喇叭放音/打断**。不含导航、运动、任务下发、急停等任何运动控制接口，不发布 `/cmd_vel`，不订阅运动话题。
- 硬件前提：G1 相机 / 麦克风 / 喇叭由 A 独占；工控机不装 ROS2、不跑 DDS、不碰 Unitree SDK。

---

## 1. 连接信息

| 项 | 值 |
|---|---|
| HTTP 基址 | `http://<A_IP>:8090` |
| WS 基址 | `ws://<A_IP>:8090` |
| 服务标识 | `service = "g1_media_bridge"`, `version = "1"` |
| 鉴权（可选） | 每个 HTTP 请求及 WS 握手带 `Authorization: Bearer <ROBOT_MEDIA_TOKEN>` |
| 端口 | 默认 `8090`（`G1_MEDIA_PORT` 可改）；A 侧 `--host` 绑定 A↔B 网段地址 |

- `ROBOT_MEDIA_TOKEN` 为空字符串时表示不鉴权，仅依赖局域网隔离；两侧配置必须一致。
- 鉴权失败：HTTP 返回 `401 {"error":"UNAUTHORIZED"}`；WS 在握手阶段直接拒绝连接（HTTP 403，不进入 WS 会话）。客户端把任何 WS 握手失败都按鉴权或不可达处理，退避重连。
- 文档/OpenAPI 页面已关闭（`/docs`、`/openapi.json` 均不提供）。

### 1.1 错误响应统一格式

所有非 2xx 响应体均为：

```json
{"error": "CODE"}
```

| HTTP | error | 触发条件 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 已配置 token 但请求未带/带错 `Authorization: Bearer ...` |
| 404 | `UNKNOWN_PLAY` | `GET /audio/play/{play_id}` 的 `play_id` 不存在或已从历史上限（64 条）中淘汰 |
| 404 | `NOT_FOUND` | 未知路径 |
| 405 | `METHOD_NOT_ALLOWED` | 路径存在但方法错误 |
| 409 | `PLAYER_BUSY` | `POST /audio/play` 时已有 `queued/playing` 任务；如需打断请先调 `POST /audio/stop` |
| 422 | `BAD_AUDIO` | WAV 非法：非 PCM16、非 16 kHz、非单声道、空/畸形、无帧、>60 s、>10 MB |
| 422 | `BAD_REQUEST` | `POST /audio/stop` 请求体不是合法 JSON/JSON 对象、含多余字段或 `play_id` 类型错误 |
| 503 | `CAMERA_DOWN` | `GET /camera/frame.jpg` 无 2 s 内新鲜帧 |
| 503 | `SPEAKER_DOWN` | 喇叭后端不可用（helper 未编译/未配置/进程异常退出/启动失败） |
| 500 | `INTERNAL` | 未预期内部错误 |

> 注意：`GET /health` 在任一设备 down 时仍返回 HTTP 200，仅对应设备字段为 `"down"`，见 §2.1。

---

## 2. HTTP 端点

### 2.1 `GET /health`

健康检查与设备状态。响应头 `Cache-Control: no-store`。

```bash
curl -s -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" http://192.168.123.99:8090/health
```

```json
{
  "ok": true,
  "service": "g1_media_bridge",
  "version": "1",
  "camera": "ok",
  "mic": "ok",
  "speaker": "ok",
  "at_ms": 1797406908492
}
```

| 字段 | 说明 |
|---|---|
| `ok` | 仅表示服务进程在线，恒为 `true`（非 2xx 时不会有本响应） |
| `service` / `version` | 固定 `"g1_media_bridge"` / `"1"` |
| `camera` | `ok`：2 s 内有新鲜 JPEG 帧；`down`：无帧或 ROS 订阅异常 |
| `mic` | `ok`：无采集异常（mock 恒 ok）；`down`：UDP 组播绑定/采集线程异常 |
| `speaker` | `ok`：喇叭 helper 可执行且进程可用；`down`：helper 路径缺失/不可执行/进程已退出 |
| `at_ms` | A 主机当前 epoch 毫秒（int） |

建议 B 侧每 2–3 s 轮询一次，根据 `camera` 决定页面显示离线/重连，不因 `speaker=down` 阻断预览与识别。

### 2.2 `GET /camera/frame.jpg`

返回最新一帧 JPEG 快照。

- 成功：`200`，`Content-Type: image/jpeg`（实际为 `image/jpeg`，帧尺寸 640×480，JPEG 质量 80），响应头 `X-Timestamp-Ms: <A 主机 epoch ms>`、`Cache-Control: no-store`。
- 无 2 s 内新帧：`503 {"error":"CAMERA_DOWN"}`。

```bash
curl -s -D /tmp/frame.h -o /tmp/frame.jpg \
  -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" \
  http://192.168.123.99:8090/camera/frame.jpg
grep -i x-timestamp-ms /tmp/frame.h
file /tmp/frame.jpg    # JPEG image data, 640x480
```

适用场景：B 侧 `CAMERA_MODE=snapshot` 兜底模式（每秒拉一帧），或识别循环需要独立取帧时。

### 2.3 `GET /camera/mjpeg`

长连接 MJPEG 流（推荐 B 侧主用，只建一条上游连接扇出给预览页与 1 fps 识别）。

- 响应头：`Content-Type: multipart/x-mixed-replace; boundary=frame`、`Cache-Control: no-store`。
- 数据格式：每个 part 如下，以 `\r\n` 分隔：

```
--frame\r\n
Content-Type: image/jpeg\r\n
Content-Length: 17502\r\n
X-Timestamp-Ms: 1797406908508\r\n
\r\n
<17502 字节 JPEG 数据>\r\n
```

| 字段 | 说明 |
|---|---|
| `Content-Type` | 固定 `image/jpeg` |
| `Content-Length` | 后续 JPEG 字节数；**解析时以该长度为准**，不要仅靠边界字符串切分（JPEG 数据内可能出现任意字节） |
| `X-Timestamp-Ms` | 该帧在 A 的采集时间（A 主机 epoch ms） |

行为约定：

- 输出帧率 ≤ 10 fps，尺寸固定 640×480；同一帧不会重复发送（时间戳不变不重发）。
- 相机 2 s 内无新帧时，服务端结束该 HTTP 响应（流关闭）；客户端应在 0.5–2 s 退避后重连同一 URL。
- 支持多个并发客户端（B 桥节点 + 调试用 curl 可同时拉流）。
- 示例（只看前 2 KB）：

```bash
curl -sN --max-time 2 -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" \
  http://192.168.123.99:8090/camera/mjpeg | head -c 2048 | strings | head -20
```

**B 侧解析建议**：按 HTTP chunked 流读取，累积缓冲区；每遇到 `--frame\r\n` 解析头部直到 `\r\n\r\n`，读取 `Content-Length` 字节得到完整 JPEG，读取后继 `\r\n`；随后进入下一 part。不合法/超长头部丢弃并重新同步，计数上报。

### 2.4 `WS /audio/mic`

从 G1 麦克风持续推送 16 kHz 单声道 PCM16 LE（s16le）音频流。

- 握手：`ws://<A_IP>:8090/audio/mic`，如需鉴权在握手请求头加 `Authorization: Bearer <token>`。
- 连接建立后服务端立即开始送流（首个音频帧可能在 hello 前后到达，客户端需能处理）。
- 服务端 → 客户端消息序列：
  1. 首条为 JSON **text** 帧：

```json
{"type":"hello","format":"s16le","sample_rate":16000,"channels":1,"chunk_ms":20}
```

  2. 之后每条为 **binary** 帧，固定 **640 字节**（20 ms × 16000 Hz × 2 字节），严格按 20 ms 节奏发送；无语音时也持续发送 640 字节静音帧（全 0），不会停流。
- 客户端 → 服务端：无需发送任何消息；服务端会读取并忽略（除断开事件外）。
- 断开：客户端关闭连接后，服务端立即停止该订阅者推送；若这是最后一个订阅者，A 侧同时关闭麦克风 UDP 采集（不下发、不缓存、不落盘）。
- 多订阅者：支持多个 WS 客户端同时连接；服务端队列拥塞时丢旧帧不阻塞采集；B 侧若处理慢，自己按帧尾对齐丢弃旧数据，不要提交半帧（PCM 帧 bytes 必须为偶数）。
- B 侧建议：只在“按钮录音”会话期间连接（或按住开始才连，松开发起识别/问答后关闭），断线后可按 0.5 s 退避重连。录音拼接见实现文档 §4.4 `voice.py`（0.4 s 尾部静音补齐）。

Python 最小示例（`websockets`）：

```python
import asyncio, json, websockets

async def record(seconds=3, token=""):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    pcm = bytearray()
    async with websockets.connect("ws://192.168.123.99:8090/audio/mic", additional_headers=headers) as ws:
        hello = json.loads(await ws.recv())
        assert hello == {"type": "hello", "format": "s16le", "sample_rate": 16000, "channels": 1, "chunk_ms": 20}
        for _ in range(int(seconds * 50)):      # 50 帧/秒
            frame = await ws.recv()
            assert isinstance(frame, (bytes, bytearray)) and len(frame) == 640
            pcm.extend(frame)
    return bytes(pcm)

asyncio.run(record())
```

### 2.5 `POST /audio/play`

在 G1 喇叭上播放一段语音（WAV）。

- 请求头：`Content-Type: audio/wav`；可选 `Authorization`。
- 请求体：完整 WAV 文件字节。硬性要求：
  - RIFF/WAVE PCM（`comptype = NONE`），**16 kHz、单声道、16 bit（s16le）**
  - 至少 1 帧，时长 ≤ 60 s，文件 ≤ 10 MB（`Content-Length` 超过 10 MB 直接判 `BAD_AUDIO`）
- 单播放槽：同一时刻只允许一个播放任务；已有 `queued` 或 `playing` 任务时返回 `409 PLAYER_BUSY`。如需打断当前播报：
  1. `POST /audio/stop`（停止当前），
  2. 重新 `POST /audio/play`。
- 成功：HTTP `202`：

```json
{"play_id":"fdef0b21-a31f-4b3e-96f6-f02219135cd9","state":"queued","duration_ms":2000}
```

| 字段 | 说明 |
|---|---|
| `play_id` | UUID v4 字符串，用于查询状态与显式停止 |
| `state` | 初始状态，`queued` 或 `playing` 均可能出现（后台线程启动时序） |
| `duration_ms` | 根据 PCM 帧数计算：`ceil(frames * 1000 / 16000)`，最小 1 |

- 失败：`422 BAD_AUDIO`（WAV 非法/超限）、`409 PLAYER_BUSY`、`503 SPEAKER_DOWN`（喇叭 helper 不可用或启动即失败）、`401 UNAUTHORIZED`。
- 示例：

```bash
curl -s -X POST -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" \
  -H "Content-Type: audio/wav" \
  --data-binary @reply.wav \
  http://192.168.123.99:8090/audio/play
```

Python（`httpx`）：

```python
import httpx
r = httpx.post("http://192.168.123.99:8090/audio/play", content=wav_bytes,
               headers={"Authorization": f"Bearer {token}", "Content-Type": "audio/wav"}, timeout=10)
r.raise_for_status()
play_id = r.json()["play_id"]
```

### 2.6 `GET /audio/play/{play_id}`

查询单个播放任务状态。

```json
{"play_id":"fdef0b21-a31f-4b3e-96f6-f02219135cd9","state":"playing","error":null}
```

| 字段 | 说明 |
|---|---|
| `state` | `queued` → `playing` → 终态之一：`done`（正常播完）、`failed`（播放失败）、`interrupted`（被 `/audio/stop` 打断）；失败详情在 `error` |
| `error` | 非失败态为 `null`；失败时为字符串，如 `"SPEAKER_DOWN"`、`"SPEAKER_ERROR"`、`"SPEAKER_TIMEOUT"` |

- 状态机：`queued → playing → done | failed | interrupted`；`queued` 阶段被 stop 直接进入 `interrupted`（不会进入 `playing`）。
- 未知 `play_id`（或已被历史上限 64 条淘汰）：`404 {"error":"UNKNOWN_PLAY"}`。
- 轮询建议：间隔 100–200 ms；总超时 = `duration_ms + 5000 ms`。B 侧不必无限轮询，超时按 `failed` 展示错误并允许重新触发。

### 2.7 `POST /audio/stop`

打断当前（或指定）播放任务。**幂等**。

- 请求体（可选）：
  - 空体、`{}`：停止当前活动播放任务；
  - `{"play_id":"<uuid>"}`：仅当该任务处于 `queued/playing` 时停止，不影响其他任务；
  - 其他字段/非法 JSON/`play_id` 为非空字符串以外类型：`422 {"error":"BAD_REQUEST"}`。
- 响应恒为 `200`：

```json
{"stopped":true,"state":"interrupted"}
```

| 字段 | 说明 |
|---|---|
| `stopped` | 本次是否实际打断了一个 `queued/playing` 任务；无活动任务或目标不存在/已终态时为 `false` |
| `state` | 固定 `"interrupted"`（请求处理完成后的约定值，不代表某个任务状态；具体任务查询见 §2.6） |

- 需与 B 侧“停止播报”按钮联动：在 ≤200 ms 内停止喇叭出声，随后目标 `play_id` 状态变为 `interrupted`。
- 示例：

```bash
curl -s -X POST -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" \
  -H "Content-Type: application/json" -d '{}' \
  http://192.168.123.99:8090/audio/stop
```

---

## 3. 时序与约定

- **时间戳时钟**：`/health.at_ms`、`X-Timestamp-Ms` 使用 A 主机 epoch 毫秒；B 侧不要假设 A/B 时钟同步，只用于相对新鲜度判断（超过 2 s 视为过期）。建议以本地接收时间计算流的活性。
- **A 侧重启/网络闪断**：A 重启后旧 `play_id` 全部失效（`UNKNOWN_PLAY`），B 侧重连即可恢复：预览单连接重连、录音会话重建、播放前先确认 `/health` 与再 `POST /audio/play`。
- **并发**：`WS /audio/mic` 与 `/camera/mjpeg` 可以同时使用；`POST /audio/play` 与 `WS /audio/mic` 互不阻塞（不同设备/进程）。
- **安全**：所有端点只读媒体或放音；无任何运动/导航/急停端点。B 侧不要把 token 下发到浏览器；预览服务 `:8080` 与机器人媒体端口应限制在机器人局域网。

---

## 4. 部署与启动（A 侧）

### 4.1 依赖安装

A 仓库已提供 `integration/requirements-media.txt`（包含 `integration/requirements-api.txt` + `pillow==12.3.0` + `numpy==2.2.6`）。首次部署：

```bash
cd /path/to/ROS2_G1_Real_Robot
bash scripts/setup_integration.sh     # 创建 .venv/g1_api 并安装依赖（需联网或本地源）
```

### 4.2 mock 模式（无机器人联调 B 侧）

```bash
cd /path/to/ROS2_G1_Real_Robot
ROBOT_MEDIA_TOKEN=your-token bash scripts/run_media_bridge.sh mock --port 8090
# mock 默认只绑 127.0.0.1；若要工控机跨机连调：
ROBOT_MEDIA_TOKEN=your-token bash scripts/run_media_bridge.sh mock --host 0.0.0.0 --port 8090
```

mock 行为：相机以 10 fps 生成 640×480 移动测试图（含帧号/时间戳）；麦克风只按 20 ms 推送 640 字节静音帧（不接真实麦）；喇叭按 WAV 时长实时“播放”但不发声。

### 4.3 real 模式（真机）

1. 先编译喇叭 helper（需 A 仓库 `vendor/unitree_sdk2` 就绪，产出 `build/g1_audio_worker`）：

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target g1_audio_worker -j
```

2. 确认相机 ROS 话题与网卡（需运控确认）并启动：

```bash
cd /path/to/ROS2_G1_Real_Robot
source scripts/env.sh real <NIC>          # 设置 G1_REAL_NIC 及 CycloneDDS 网卡
export G1_CAMERA_TOPIC=/camera/color/image_raw   # 示例：以运控确认的实际话题为准
# 可选：G1_CAMERA_TYPE=image|compressed（默认 image）、G1_CAMERA_QOS=sensor|default（默认 sensor）
ROBOT_MEDIA_TOKEN=your-token bash scripts/run_media_bridge.sh real --host <A_IP> --port 8090
```

- real 模式强制要求：`G1_REAL_NIC` 已设置、`G1_CAMERA_TOPIC` 非空、`--host` 或 `G1_MEDIA_HOST` 非空（避免误绑 `0.0.0.0`）。
- 麦克风默认订阅 UDP 组播 `239.168.123.161:5555`（与 SDK 示例一致），可用 `G1_AUDIO_GROUP` / `G1_AUDIO_PORT` / `G1_AUDIO_LOCAL_IP` 调整；多网卡时 `G1_AUDIO_LOCAL_IP` 填接 G1 网络的 A 主控 IP。
- 喇叭 helper 通过 stdio 子进程协议驱动 `AudioClient::PlayStream/PlayStop`；`G1_AUDIO_WORKER` 可覆盖可执行路径（默认 `build/g1_audio_worker`），参数自动传 `G1_REAL_NIC`。

### 4.4 环境变量汇总

| 变量 | 默认 | 说明 |
|---|---|---|
| `ROBOT_MEDIA_TOKEN` | 空（不鉴权） | HTTP/WS Bearer token；A/B 两侧一致 |
| `G1_MEDIA_MODE` | `mock` | 未命令行指定模式时的默认模式（`mock|real`） |
| `G1_MEDIA_HOST` | mock=`127.0.0.1`，real 必填 | 监听地址；real 请用 A↔B 网段地址 |
| `G1_MEDIA_PORT` | `8090` | 监听端口 |
| `G1_MEDIA_LOG_LEVEL` | `info` | uvicorn 日志级别 |
| `G1_CAMERA_TOPIC` | 无（real 必填） | ROS 相机话题，绝对路径 |
| `G1_CAMERA_TYPE` | `image` | `image`（`sensor_msgs/Image`）或 `compressed`（`CompressedImage`） |
| `G1_CAMERA_QOS` | `sensor` | `sensor`（`qos_profile_sensor_data`）或 `default`（depth 10） |
| `G1_AUDIO_GROUP` | `239.168.123.161` | 麦克风 UDP 组播地址 |
| `G1_AUDIO_PORT` | `5555` | 麦克风 UDP 端口 |
| `G1_AUDIO_LOCAL_IP` | 空（`0.0.0.0`） | UDP 组播加入的本机接口 IP；多网卡建议显式指定 |
| `G1_AUDIO_WORKER` | `<repo>/build/g1_audio_worker` | 喇叭 helper 可执行文件路径 |
| `G1_REAL_NIC` | 空（由 `scripts/env.sh real <NIC>` 导出） | 机器人侧网卡名；mock 模式检测到该变量会拒绝启动 |

命令行参数：`mock|real`（位置参数，缺省取 `G1_MEDIA_MODE`）、`--host`、`--port`、`--token`、`--log-level`。

---

## 5. B 侧接入实现要点（对照 `src/bridge/`）

- `robot_media.py`：用 `httpx` 调 HTTP、`websockets` 连 `/audio/mic`；超时建议连接 3 s、普通请求 10 s；流式读取不设短超时，断线由上层重连并标设备 down。
- 预览/识别：只建一条 `/camera/mjpeg` 上游连接（按 §2.3 Content-Length 切帧），维护最新 JPEG + `X-Timestamp-Ms`；预览客户端各取最新帧（慢客户端丢旧帧）；识别循环 1 fps 取 ≤2 s 新鲜帧。无帧/断流时页面显示 camera down，退避重连；`/camera/frame.jpg` 作为 snapshot 兜底。
- 语音：按钮开始 → 连接 `/audio/mic` 收 640 B/20 ms PCM；按钮结束 → 拼 16 kHz mono PCM16 WAV（0.4 s 尾部静音补齐，≤60 s）→ `/v1/asr` → `/v1/ask` → `/v1/tts/wav` → `POST /audio/play`；轮询 `GET /audio/play/{id}`；停止播报 → `POST /audio/stop`。
- 失败处理：映射 §1.1 错误码到页面状态，不崩溃；`PLAYER_BUSY` 时先 stop 再重试一次；`SPEAKER_DOWN`/`CAMERA_DOWN` 展示设备离线并继续轮询 `/health`。

### 5.1 快速验收清单（B 侧联调 A 时逐项打勾）

```bash
# 1) 健康检查
curl -s -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" http://<A_IP>:8090/health
# 2) 单帧快照
curl -s -o /tmp/f.jpg -w '%{http_code} %{content_type}\n' -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" http://<A_IP>:8090/camera/frame.jpg
# 3) MJPEG 前若干字节
curl -sN --max-time 2 -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" http://<A_IP>:8090/camera/mjpeg | head -c 512 | strings
# 4) 播放 WAV（16k/mono/16bit，<=60s）
curl -s -X POST -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" -H "Content-Type: audio/wav" --data-binary @reply.wav http://<A_IP>:8090/audio/play
# 5) 查询/打断
curl -s -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" http://<A_IP>:8090/audio/play/<play_id>
curl -s -X POST -H "Authorization: Bearer $ROBOT_MEDIA_TOKEN" -H "Content-Type: application/json" -d '{}' http://<A_IP>:8090/audio/stop
```

- [ ] 无 token / 错 token → 401 `UNAUTHORIZED`（配置 token 时）
- [ ] `/health` 字段齐全，拔相机源后 `camera=down` 但服务仍 200
- [ ] `/camera/frame.jpg` 为 640×480 JPEG 且带 `X-Timestamp-Ms`
- [ ] `/camera/mjpeg` 可被 ≥2 客户端同时拉流，停帧约 2 s 后断流可重连
- [ ] WS `/audio/mic` 先收 hello 再连续收 640 B/20 ms 帧；断开后 A 侧采集停止
- [ ] 合法 WAV → 202 + `play_id`；播放中再发 → 409 `PLAYER_BUSY`；状态轮询到 `done`
- [ ] `/audio/stop` 返回 `stopped:true`，播报 ≤200 ms 内停止，状态为 `interrupted`；重复 stop 返回 `stopped:false`
- [ ] 非法 WAV（8 kHz / 双声道 / 8 bit / 空 / 畸形）→ 422 `BAD_AUDIO`
- [ ] 未知 `play_id` → 404 `UNKNOWN_PLAY`
- [ ] A 进程重启后 B 侧重连可恢复

---

## 6. 尚待运控/真机确认项

1. **相机话题与 QoS**：real 模式需要运控提供 G1 相机在 ROS2 中的实际话题（以及是 `Image` 还是 `CompressedImage`、是否需要 `sensor` QoS）。
2. **麦克风组播网卡与地址**：确认 G1 音频组播 `239.168.123.161:5555` 在 A 运行机上的可达性，多网卡时填写 `G1_AUDIO_LOCAL_IP`。
3. **喇叭 helper 实机验证**：`g1_audio_worker` 已按 SDK2 示例实现（`PlayStream/PlayStop`，stdio 协议），需上机确认与 `g1_audio_client_example` 相同的 `app_name`/流控行为并实际出声；如运控有现成音频业务进程，需约定由谁独占音频通道。
4. **token 约定**：两侧统一生成/保存 `ROBOT_MEDIA_TOKEN`，不写入代码仓库或浏览器可见位置。
5. **实机 IP 与端口**：确认 A 实际部署机 IP（192.168.123.x 同网段或 10.10.0.x 点对点）以及 8090 端口在工控机侧可达。
