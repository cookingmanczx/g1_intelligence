# ROS2_G1_Intelligence

宇树 G1 智能导览应用的工程师 B 工作区。可在没有机器人的 Linux 上启动，完成“识别展品 → 讲解 → 追问 → 提出导览请求”的独立业务联调。所有任务均走本机模拟调度器。演示点位与机器人地图无关。工程不依赖 A 的源码或 Python 包。

## WSL2 第一次运行

Windows 安装 WSL2 的 Ubuntu 22.04，在 Linux 家目录解压工程。在工程根目录执行。终端一保持运行。

```bash
sudo apt update
sudo apt install python3-venv ffmpeg curl unzip git
bash scripts/setup.sh
bash scripts/run_mock.sh
```

终端二进入同一目录。

```bash
bash scripts/run_demo.sh
bash scripts/run_rag.sh "青铜鼎的造型"
bash scripts/preflight.sh mock
bash scripts/preflight.sh offline
bash scripts/preflight.sh real
```

浏览器打开 http://127.0.0.1:8765/docs 查看 OpenAPI。点 Authorize，输入本机 `runtime/tokens.env` 中相应角色的 token 值。普通查询用 VIEWER，互动和任务用 OPERATOR，知识及人员管理用 ADMIN。每次启动只绑定本机回环。Ctrl+C 或 `bash scripts/stop_all.sh` 关闭服务。

## 使用本地模型和设备

```bash
sudo apt install libportaudio2 espeak-ng
bash scripts/setup.sh speech
bash scripts/setup.sh face
bash scripts/setup_models.sh asr-small
bash scripts/setup_models.sh face
bash scripts/run_offline.sh
```

Offline 和 Mock 需要轮流占用同一个服务端口。Offline 会实际合成并播放中文。没有可用扬声器时任务状态会记录错误。麦克风使用命令在独立进程读取单声道 16 kHz 音频，向同一播放服务查询静音状态。

```bash
# 服务已启动后，在第二个终端运行
bash scripts/run_vision.sh data/ding.png --enroll 青铜鼎
bash scripts/run_vision.sh data/view.png
bash scripts/run_vision.sh usb:0 --stream --fps 2
bash scripts/run_speech.sh mic --seconds 30
bash scripts/run_speech.sh private/command.wav
bash scripts/run_rag.sh "展厅入口有什么"
```

说“你好小宇，去展厅入口”。空唤醒后 12 秒内可以继续发令。语音入口识别为中文转写后匹配唤醒词，未做专用远场 KWS 训练。高噪声或需要播放中打断时，应在目标硬件评估阵列处理和 AEC。手动暂停时可在回声尾部结束后重新接收语音。

## 数据与目录

- `src/vision` 保存展品空间颜色特征、可选 YuNet/SFace 人脸对齐与向量匹配。默认人员阈值 0.55，仅为待校准的余弦相似度。
- `src/speech` 实现 PCM 输入、软噪声门、能量 VAD、流式 Vosk、中文 eSpeak NG、优先级播放队列。Mock 播放可辨识的测试音。
- `src/knowledge` 实现文档抽取、增量分块、SQLite 历史版本、2048 维字符/词哈希向量、相似度排序、摘录式问答。低于最低相关度或模型判断无依据时返回资料不足。
- `src/interaction` 按会话维护最近展品和唤醒窗口。识别事件短时间去重，任务回执按请求 ID 持久化。
- `src/robot` 保存意图白名单、时效/点位/角色检查及模拟任务进度。`interfaces` 提供可导入的 JSON Schema 与 OpenAPI 快照。
- `src/adapters` 对接媒体文件、USB、ROS 图像及相机标定输入，原厂相机/音频接口预留在 unitree.py。
- `data` 提供自绘展品图、变化视角图、负样本与示例知识。生成合成音频与视频的命令为 `source scripts/env.sh && .venv/bin/python -m scripts.fixtures`。
- `docs/evidence` 保存本次执行结果。再次验收默认写到 `logs/`，按模式分开。模型、密钥、人员样本、运行数据库均留在本机。

## 配套说明

[安装、模型与使用](docs/操作手册.md) · [A/B/C 接口与集成](docs/三方接口.md) · [真机与部署](deployment/真机与机载.md) · [实测结果及待办](docs/验收报告.md) · [上游依据和许可](docs/上游依据.md)
