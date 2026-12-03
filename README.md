<p align="center">
  <img src="assets/workspace.png" width="96" height="96" alt="Personal Workspace 应用图标">
</p>
<h1 align="center">Personal Workspace</h1>
<p align="center">一个 Windows 个人工作台，把项目、待办和工时放在同一个窗口。</p>
<p align="center"><a href="#快速开始">快速开始</a> · <a href="#数据位置">数据与备份</a> · <a href="#测试与打包">构建 EXE</a></p>

## 日常使用

| 功能 | 使用方式 |
| --- | --- |
| 任务看板 | 拖动事项更新进度，完成后拖入档案箱。 |
| 工时记录 | 用圆环查看今日工时进度，回顾或补录历史记录。 |
| 界面偏好 | 在中英文界面、深浅色主题之间切换。 |
| 备份与迁移 | 在设置中导出 JSON，在另一台电脑上导入即可恢复。 |

## 快速开始

需要 Windows、Python 3.12 和 Microsoft Edge WebView2 Runtime。在项目目录打开终端并运行：

```powershell
python -m pip install -r requirements.txt
python main.py
```

使用 Conda 时，可运行 `conda env create -f environment.yml` 创建环境，再运行 `conda activate workspace` 和 `python main.py`。

## 数据位置

首次启动时工作台为空。应用将记录写入本机的 `%LOCALAPPDATA%\Workspace\workspace.db`，每日数据库备份位于同目录的 `backups` 文件夹。数据库和导出的 JSON 均含明文工作记录，请妥善保管。

## 测试与打包

```powershell
python -m unittest -v test_workspace test_window_chrome
.\build.bat
```

打包成功后，运行 `dist\Workspace.exe` 即可打开工作台。目标电脑需要安装 WebView2 Runtime。
