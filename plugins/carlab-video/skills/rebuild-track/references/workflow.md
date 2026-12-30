# 录像复现数据格式与执行方法

## 观测文件

用 [oval-video.json](oval-video.json) 查看可执行的合成示例。每段录像单独建目录，保留观测文件，修改时使用新文件名。项目中优先用当前 CarLab/reconstruct.py。没有项目时把随附脚本写到可执行的工作目录，用 Python 3.10+ 运行。生成地图只需标准库。

- name 是本次赛道名，width_m 为道宽，单位 m。start 为 [起步 X 米, 起步 Y 米, 航向度]，+X 方向为 0，逆时针为正。输出地图中航向改为弧度。
- segments 是有序中心线。["line",3.1] 沿当前切向前进 3.1 m。["turn",-90,0.65] 以 0.65 m 半径右转 90°，正角左转。脚本计算圆心和端点，圆弧长度等于半径乘转角弧度绝对值。终点应回到起点，位置容差 3.5 cm，航向差不超过 0.5°。闭合误差优先回查遮挡段和单位，避免用突兀的短直线补缺口。
- objects 为设施列表。primitive 是从 0 开始的图元序号，along 是从该图元起点走过的米数。kind 可取 zebra、brick、ramp。红砖 offset 单位 m，正为左。坡桥仅放直线，height、platform、radius 单位 m，angle 单位度，检查坡脚落在该直道上。实际未知的参数必须标作假设。
- 连续完整一圈才提供 video_start_s 和 gates。前者是原片中车辆开始运动的秒数。每个路标为 [名称, 从发车处沿中线累计的米数, 原片绝对秒数]，先写首次过线，最后用 "lap" 表示再走一圈回到同一条线。里程与时间严格递增。路标名优先用不超过 8 个汉字的短名称。缺时刻时省略 gates，另在 evidence 中保留零散观测。
- evidence 可记录 source、视角、比例尺、有效时间段、每个图元的观测时刻、尺寸来源、候选值和不确定性、遮挡、拟合用与留出检验用路标。不要将未观测路标填写成录像实测。

## 单镜头投影

可用 NumPy 执行 python -B -X utf8 reconstruct.py shot.json --project。每个镜头单独建文件。controls 和可选 checks 每行为 [像素 u, 像素 v, 地面 X 米, 地面 Y 米]。pixels 是要转换的 [u,v]。所有坐标使用同一裁切、分辨率和左上原点。下面仅为合成测试。

~~~json
{"controls":[[0,0,0,0],[400,0,4,0],[400,400,4,4],[0,400,0,4]],"checks":[[100,200,1,2]],"pixels":[[100,200],[200,100],[300,200]]}
~~~

读取 xy_m、step_m 和 check_rms_m。相邻测点的直线间距可用于法向道宽或直线段。三点以上非共线测点还输出 radius_m 和 radial_rms_m，仅对单段圆弧有意义。只有四个拟合点时，拟合残差近零不能证明标定准确。没有独立检验点就说明。标定点近共线、外推太远或残差大时退回相对尺度。

## 导出与复跑

在 CarLab 目录按下列方式运行，替换示例文件名和控制器。先检查项目说明。自定义输出及试跑使用独立目录，勿覆盖已有地图。脚本的 segment_ends_m 是各段末端的累计里程，可用于复核路标。

~~~powershell
python -B -X utf8 reconstruct.py observations.json --out scene.track.json
python -B -X utf8 -m unittest -v test_lab test_video_map
python -B -X utf8 report.py --track scene.track.json --modes vision --speeds 1.6 --set seed=42
python -B -X utf8 report.py --rerun 路径/run.json --set hz=50
python -B -X utf8 compare_final.py 原片.mp4 路径/run.json
~~~

- 不支持 --track 的旧版可通过网页导入地图。无本地 CarLab 时不要声称已通过闭环测试。vision 为基础扫线，lucky 为已接入的本机 C，zou 为已适配的走马观碑。选与任务匹配且本机存在的控制器，确认仿真时限。车载相机更新频率与录屏帧率分别记录。
- 依次查看 summary.csv、splits.csv、focus.json，再查 frames.csv。界面帧号为 i+1。累计差为仿真过线后用时减录像过线后用时。区间差为相邻累计差之差。路标插值仅用于显示。偏离、录像变速、截断和主动停车要单列。对照有多个变化时说明混杂因素。
- 本机新版 compare_final.py 支持有录像路标的单圈完赛记录，依赖 imageio-ffmpeg、Pillow、Windows 微软雅黑和相同的控制器版本。确认视频与观测匹配、时长覆盖目标，抽查开头、中间、终点，保留片内原速，默认静音。其余情况优先交付分段和关键帧。
