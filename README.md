# Personal Workspace

一个面向 Windows 的个人工作台，把项目、待办事项和每天的工时记录放在同一个窗口。界面支持中英文切换和深浅色主题。

## 日常使用

- 在看板上拖动事项，更新进度，也可以把完成的事项拖入档案箱。
- 通过今日工时圆环查看进度，在工时记录中回顾历史或补录时间。
- 在设置中导出 JSON 备份，也可以在另一台电脑上导入并恢复数据。

## 从源码运行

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
