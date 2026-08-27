# 自动 AA 分账系统

一个完全本地运行的 Python 桌面应用。支持多个分账群组、历史日期项目、多币种、逐项选择使用人，以及精确到分的自动均分汇总。

每条消费都能独立选择货币，也可多选消费后批量修改货币。最终账单可以自由选择输出货币，并按最新公开参考汇率换算汇总。

## 运行

需要 Python 3（通常已自带 Tkinter）：

```bash
python3 app.py
```

账单与程序文件分开保存。软件会在当前用户的 Documents（文档）目录创建 `ASBS` 文件夹：

```text
Documents/ASBS/bills.db
```

备份这个文件即可备份全部账单。旧版本放在程序目录的 `bills.db` 会在首次启动时自动迁移。

## 测试

```bash
python3 -m unittest -v
```

## 打包

macOS：

```bash
python3 -m pip install -r requirements-build.txt
sh build_macos.sh
```

输出为 `dist/ASBS.app`。

Windows：

```bat
python -m pip install -r requirements-build.txt
build_windows.bat
```

输出为 `dist\ASBS.exe`。仓库也包含 GitHub Actions 工作流，可在 GitHub 的 Actions 页面手动生成 Windows 版本。
