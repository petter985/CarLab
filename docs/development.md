# 团队开发与测试

## 没有车端工程也能开发

安装后可直接在项目根目录运行以下命令。第一条只依赖 Python 环境，第二条使用内置控制器生成一份基线。导出目录由 CARLAB_DATA 指定。若要与个人旧记录隔离，请在启动前选一个新目录。

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:CARLAB_DATA = Join-Path $PWD "local\dev-data"
& $py -B -X utf8 desktop.py --check
& $py -B -X utf8 report.py --modes vision --maps oval --speeds 1.6
& $py -B -X utf8 server.py --no-open
```

最后一条会持续运行。在浏览器打开终端打印的地址，按 Ctrl+C 停止服务。运行 Windows 批处理出现 Python 缺失时，先确认 python.exe 可用。安装失败时在终端运行 `python -m venv .venv`，然后执行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`，根据报错修复网络或环境。

## 代码从哪里改

| 开发任务 | 主要入口 | 验证重点 |
| --- | --- | --- |
| 调整相机、投影或路面采样 | world.py、bridge.py | 同姿态下原图、俯仰、视野与遮挡 |
| 车模、编码器、干扰与时序 | sim.py 的 Run.step 和 _integrate | 每 5 ms 反馈、量化、延迟、附着限制 |
| 新增单文件 C 算法 | native/controller.h、examples/controller.c | fresh、方向、PWM 和停止信号 |
| 多文件 C 工程及环岛实验 | native.py、native/host.c、point_ring.c | 编译清单、映射、状态变化与实际绕行角 |
| C++ 工程适配 | zou.py、zou_host.cpp | 源码版本、缩放、编码器单位 |
| 地图、国赛路标与评测 | editor/、race.py、world.py、reconstruct.py | 几何连续、路口、圈数、实际绕行 |
| 播放和数据显示 | ui/app.js、ui/index.html、ui/style.css | 暂停、预取、单步、异常跳转与回放 |
| 导出及存储 | server.py、report.py、run_video.py、storage.py、retention.py | 时间戳、原始与处理帧、失败保留、旧记录保护 |
| 实车数据 | telemetry.py、sync_streams.py、plugins/carlab-video/skills/ | 毫秒与微秒、时钟、丢帧、独立验证 |

## 接入 C 代码

最小示例依赖 C 编译器。把示例复制成新的 .c 文件，保留 control 函数签名。测试自己的代码时替换命令中的路径。不要运行来历不明的控制器，编译出的进程有当前用户的本地权限。

```powershell
& $py -B -X utf8 server.py --plugin examples/controller.c
# 或者在服务退出后批量试跑
& $py -B -X utf8 report.py --modes plugin --plugin examples/controller.c --maps oval,s --speeds 1.6
```

每个控制周期调用一次 control。只有 fresh 为 1 时图像更新，输入为 188 × 120 灰度数组。左、右编码器是本周期有符号脉冲增量，dt 单位为秒。yaw_rad_s 左转为正。左右 PWM 输出范围为 ±8000，显示用 angle_rad 右转为正。stop 表示主动停车。控制器不能读取地图真值、路标和评分结果。

### 已有同接口车端工程

每位队友将自己获授权的源码放在仓库外。LUCKY_CODE 指向包含 image.c、motor.c、track_center.c 等文件的 **code 目录**。编译所需的完整清单见 native.py 的 PROJECT，当前清单共 19 项。环境变量只影响当前终端及其启动的程序。

```powershell
$env:LUCKY_CODE = "D:\Team\Firmware\Seekfree_CYT4BB_Opensource_Library\project\code"
& $py -B -X utf8 quick_check.py --status
& $py -B -X utf8 quick_check.py
& $py -B -X utf8 quick_check.py --case fast --mode both --force
```

源码变化后重新生成控制器，项目 .cache/compile.log 保存最近一次编译日志。原算法和环岛实验版共用同一套视觉处理，额外逻辑只在实验版启用。两人复现结果时应核对车端代码版本、CarLab 提交、地图标识、初始参数和种子。quick_check 的复用记录不能作为一次新的独立试验。

走马观碑适配需要匹配源码摘要的本地工程。ZOUMA_ROOT 指向包含 project 子目录的父目录。未取得源码时可用 `report.py --final --set mode=vision` 试跑同一场景；单独使用 --final 会选择走马观碑。

## 从一帧追到控制输出

1. 浏览器通过 POST /api/new 创建会话，/api/next 每次最多取 20 个计算帧。重置会更换会话 ID 和控制器进程，消除静态变量残留。
2. 相机按当前姿态生成原图，应用延迟与丢帧。每个相机周期执行 200 / hz 次 5 ms 控制步骤。仿真时间与浏览器播放速度独立。
3. 取 frames.csv 里首次偏离前后的几行，比较 sensor_time、angle、yaw、pwm_l、pwm_r、enc_l、enc_r 和 slip。视觉角先变化通常应先查图像；轮速差达到要求而车身角速度受限时，再查附着和车辆模型。结论仍需实测。
4. 保存的 run.json 可从界面重新导入。可用 `& $py -B -X utf8 report.py --rerun "完整路径\run.json"` 重跑。参数文件不包含对应的车端源码，若版本不匹配不能宣称复现了原试验。

## 提交前检查

```powershell
# 纯 Python 示例和地图
& $py -B -X utf8 -m unittest -v test_video_map test_lab.Check.test_maps test_lab.Check.test_determinism
# 完整套件，包含示例 C 编译与 MP4 导出
& $py -B -X utf8 -m unittest discover -v
```

完整套件需要编译器。安装 Node.js 后 test_server 会额外运行 test_ui.js，在临时本地服务上验证网页操作。缺少私有工程时相关测试将跳过，记录实际运行数和跳过数。不要把跳过项写成验证通过。

请在 [协作说明](../CONTRIBUTING.md) 的流程下提交。实际数据放在仓库外或 local/ 下。保持编辑器原许可声明。当前模型简化了驱动和轮胎行为，模型改动须报告标定来源与留出试跑表现。
