# B V2.0 独立适配扩展
原B识别、问答、接口和Mock服务不改。无需重新下载模型或创建环境。未提供B最新完整源码，因此新增可调用适配器和命令行入口，尚未自动接入原B HTTP事件处理器或实际C调度服务。

- `bash G1_Intelligence_V2/run.sh check`：4项纯软件单测。
- `bash G1_Intelligence_V2/run.sh media devices`：列出实际音视频设备；没有设备就留待到货，不报硬件通过。
- `bash G1_Intelligence_V2/run.sh media camera --device 0 --output private/g1_camera.jpg --consent`：仅实际USB设备号为0时，拍一张授权图像，不覆盖旧文件。
- `bash G1_Intelligence_V2/run.sh media record --device 实际输入ID --seconds 5 --output private/command.wav --consent`：真人授权录音。WAV存在时使用已有样本或指定新名称，不覆盖。`media wav --input private/command.wav` 检查采样率、RMS、削波；`media asr --input private/command.wav` 用本地Vosk转写，需人工对比 reference.txt。
- `media play --device 实际输出ID --input private/command.wav --consent`：显式设备播放，调用返回不能证明实际听见或来自G1扬声器。
- `ros-image --topic /实际图像话题 --type raw --output private/g1_ros_image.jpg --consent`：加载ROS2 Humble和实际网卡配置、domain0、localhost_only=0后运行；支持 raw/compressed；只保存一帧新鲜图像，非连续视频流，也不假设G1默认话题。原厂音视频流、SDK音频上传/播放等需厂商接口适配，未提供真机驱动。
- `business --port 8765 status` 同机；跨机SSH转发后 `business --port 18765 status`；读取 `private/a_observer.token`。`business --port 18765 task 实际task_id --session 实际session_id --watch 30` 只读查询，断线/重启失败闭合，不把模拟成功当真机到达。
- `business intent --kind navigate --point entrance --confidence 0.9 --text '去展厅入口' --output private/c_intent.json` 生成A共享候选B->C协议示例；点位和置信度须以C审核/实际B解析结果为准。只输出文件，不下发任务。
- 保留 `bash scripts/prearrival.sh check` 和 `G1_PORT=8766 bash scripts/run_mock.sh`、`G1_PORT=8766 bash scripts/run_demo.sh` 原流程。真人、人脸、外设、真实LLM/联网仍分别验收；不修改 private/prearrival.env 或旧测试。
