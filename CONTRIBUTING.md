# 开发约定

安装 `python -m pip install -e '.[dev]'`，提交前执行 pytest、ruff check 和 ruff format --check。优先为几何公式、单位转换、持久化与科学计算故障补充可解释的测试。不要将真实求解器调用加入公共 CI。

输入输出契约改变时同步更新 Pydantic 模型、schema_version、接口文档和测试。不要把工艺常数硬编码进算法。不要导入未经明确授权的 PDK、许可证或研究数据。公开分发与许可证另行确定。

原生客户端使用 PySide6 / Qt Widgets。`tests/test_desktop.py` 在 offscreen 平台验证窗口、输入、任务回传、导入和持久化；不依赖浏览器或商业许可证。手工验收时运行 `ringforge desktop`，确认原生菜单、文件对话框、快捷键和窗口绘图正常。变更桌面页面时保持领域计算位于公共模块，不将公式复制到控件中。
