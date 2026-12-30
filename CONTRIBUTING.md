# 协作开发

## 第一次参与

仓库所有者在 GitHub 仓库的 Settings → Collaborators 中按账号邀请队友。接受邀请后用自己的账号克隆。车端工程的读取权限需要单独授予。不要共享登录凭据。

```powershell
git clone https://github.com/petter985/CarLab.git
cd CarLab
.\Setup.cmd
.\Start.cmd
```

## 一次修改一个问题

1. 从最新 main 新建分支。视觉、控制、车模、赛道各用独立分支。涉及多个因素时先记录原始结果。
2. 保持地图、车模、相机、起点、速度、干扰和随机种子不变，只切换待比较算法。未完赛时报告首次异常和偏离，不单看圈时。修改底盘模型时另开实验，用未参与拟合的实车记录验证。
3. 提交前运行相关测试，检查暂存内容。只提交源码、可公开给队内的最小测试样例和文档。不要提交原始日志、用户文件路径、固件副本或令牌。
4. 推送分支，向 main 开 Pull Request，指定另一名队友复核。合并后再拉取 main。不强推共享分支。

```powershell
git switch main
git pull --ff-only
git switch -c feature/ring-exit
# 编辑后，按实际改动替换下面的文件名
.\.venv\Scripts\python.exe -B -X utf8 -m unittest -v test_lab
git add point_ring.c test_lab.py
git diff --cached --stat
git diff --cached --check
git commit -m "调整远环出口选边并增加回归测试"
git push -u origin feature/ring-exit
```

## 评审依据

- 能独立复现的命令和输入条件。报告仓库版本、控制器构建标识、地图标识和测试是否复用。
- 先列通过和失败的工况，再比较相同区间的横向误差、丢线、角速度和轮速差。保留不利结果。
- 试跑输出的 run.json 可能有 controller_source 本机路径。分享前检查脱敏。界面单次记录自动轮换，长期基线应另存，避免将个人 runs 目录加入版本控制。
- 修改上游编辑器时保留 editor/LICENSE、editor/NOTICE.md 和已有来源说明。第三方固件按其各自许可与团队权限管理。
