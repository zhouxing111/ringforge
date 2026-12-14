# 本地验收记录

## v0.4.0 · L25 正交工况 · 2026-12-14

- 完整本地测试 **148 passed**。新增 17 项正交数值 / 边界 / 追溯 / 导出 / 事务测试、3 项原生 L25 对话框测试及 1 项结果记录测试。
- 独立检查四列的各水平出现次数与全部六对因素的 25 种组合；确认全零工况为 L25-13，包含在每个设计的 25 组内。
- 验证 nm→µm 换算、间隙与线宽独立语义、总线线宽选项、刻蚀 / Slab 关系、三种变宽形状、种子复现、25/150 组生成及 JSON / CSV 往返。
- 验证整批参数拒绝与数据库写入失败的全事务回滚，保证不留下部分工况；队列顺序与预览一致。
- macOS Cocoa 实机显示 25/150 组预览并在临时工作区加入 150 项待运行任务；截图位于 artifacts/l25-25.png、artifacts/l25-150.png。没有启动 FDTD。
- CLI 实际导出 artifacts/l25-default-export/，包含 25 个参数 / 米制几何包、conditions.csv 和 manifest.json。R=8 µm 的实际半径集合为 7.995、7.997、8、8.003、8.005 µm。
- Ruff 与格式检查通过，0.4.0 wheel 和源码分发包构建成功。真实正交 FDTD 研究仍需 Windows 模板和物理收敛验收。

## v0.3.0 · 模板驱动的 FDTD 队列 · 2026-12-07

- 完整本地测试 **125 passed**，包含 11 项队列 / 录制式 FDTD API 测试和 16 项原生桌面测试。上游 Starlette / HTTPX 弃用提示一条。
- 覆盖任务参数冻结、非法状态转换、同工作区唯一进程锁、中断恢复与新任务重试；模板只读保护、真实坐标自动定位、C 波段扫描配置、两任务串行运行、当前项结束后停止、失败阻止后续任务、方向错误不产生有效 CSV，以及连接 / 运行 / 关闭协议。
- 录制式 API 明确标记为 RECORDING_TEST_API，仅在临时测试目录生成测试文件；这些测试不调用 lumapi，也不是物理结果。
- macOS Cocoa 原生检查五个主页面和六组基准预览，1080×720 主窗口可用，读取六组已有光谱且未改写工作区配置。截图和记录在 artifacts/v0.3.0/。
- Ruff、格式检查通过，0.3.0 wheel 与源码分发包构建成功；新增队列、工作进程和离线接入文档包含在包内。本地 macOS 启动器已重建。
- 尚未取得用户实际 FSP 模板，未在 Windows 真实许可证环境执行本次队列。必须先验收模板对象映射、模式源、材料堆叠、端口截面、PML 与网格 / 时间收敛，再采集六组物理结果。

## v0.2.0 · C 波段基准库 · 2026-12-07

- 完整测试：**111 passed**，15.14 秒。包含 15 项参数化基准测试和 13 项原生桌面测试；另有 29 项通用批量协议草案测试。上游 Starlette / HTTPX 弃用提示一条。
- Ruff 检查、格式检查及 git diff --check 通过。wheel 与源码分发包构建成功，包含六组冻结 YAML、公共条件、清单和四份离线文档。
- 六组解析中心线周长一致；验证真实弧长变宽、跑道直段恒宽和接点采样、同形配对中心线一致、42 工况的固定中心线 / CD 间隙 / Slab 关系，以及导出覆盖保护。
- 客户端验证六组预览、键盘行选择、D06 载入、独立线宽模式、线宽图导出及快照保存。
- macOS Cocoa 实机检查四个主页面、六组基准预览和 1080×720 主窗口。读取六组已有光谱，未改写工作区配置。截图及记录在 artifacts/v0.2.0/。
- CLI 实际导出 artifacts/cband_pilot_3x2/：42 个几何配置包、六组名义结构 / 线宽 SVG 及 manifest；solver_executed=false、fdtd_validated=false。生成物不提交 Git。
- 修正桌面测试等待循环对 Python 绘图线程的 GIL 占用；以 time.sleep 释放线程运行机会，保留原有 10 秒状态超时。
- 已重建 v0.2.0 的本地 macOS 开发启动器。Windows 与 lumapi 实机验收仍待工作站执行。

本次范围为基础设施和几何基准。通用控制点 / 任意分段 CSV 导入仍是 2.0 草案；未生成或声称存在全波光谱、FSR、Q 等物理基准结果。

## v0.1.1 Desktop 历史记录

后续协议设计补充：`tests/test_design_batch_v2.py` 的 **29 项协议测试通过**，覆盖六种示例设计、配方引用、周期控制点、跨闭合区间、过渡长度、工况参数、重复 ID、错误行定位和只读预检。6 个设计×7 个工况展开为 42 个待验证案例。此项不代表版本 2 轮廓、客户端导入或 FDTD 已实现，详见 `GEOMETRY_IMPORT_V2.md`。

验收日期：2026-12-05（用户时区 Asia/Shanghai）。本机为 macOS 26.5.2、Python 3.13、PySide6 6.12.1。Windows 与商业求解器未参与本次实机验收。

## 自动检查

- `python -m pytest -q`：**64 passed**。另有可选 API 测试使用的上游 Starlette / HTTPX 弃用提示，不影响测试完成。
- 调整原生主题后单独重跑 `tests/test_desktop.py`：**11 passed**。
- `ruff check src tests examples scripts`：通过。
- `ruff format --check src tests examples scripts`：通过。
- `python -m build --no-isolation`：wheel 和源码分发包均构建成功。
- wheel 内容检查：包含原生页面、主题、图标、配置、本地文档与 GUI 启动入口；没有网页界面资源。
- macOS .app 启动器生成并由 LaunchServices 打开，确认原生客户端进程运行。它依赖当前源码工作区的虚拟环境，不是独立签名安装包。

数值测试包括圆环周长与面积解析对照、椭圆曲率、变宽耦合宽度、半环多边形无面积重叠、50 组合法结构的采样收敛、工艺偏差关系、合成 Lorentzian 光谱的线宽和 FSR。欠分辨谱线不会被提升为已验证 Loaded Q。

## 原生客户端验收

`tests/test_desktop.py` 通过 Qt offscreen 平台验证以下场景，持久化写入临时工作区：

1. 原生窗口初始化、几何和截面 SVG、画布缩放与适应窗口。
2. 键盘编辑工艺、派生 Slab、保存及重新读取。
3. 椭圆与变宽切换、非法几何拒绝、修正后恢复。
4. 输入合并和过期后台计算结果丢弃。
5. CD 偏差、设计快照、米制 JSON 与 SVG / PNG / PDF 导出。
6. 原生 CSV 导入对话框、列映射、米制波长、负向 Drop 修正及刷新恢复。
7. 光谱分析、相对 dB、无效波长窗口、分析记录与图表导出。
8. 无效 CSV 被拒绝且明确显示错误。
9. 原生窗口关闭时可取消，保护未保存修改。
10. CLI 默认启动桌面，桌面模块不导入 FastAPI、Uvicorn 或 Qt WebEngine。
11. 本地三份文档直接在 Qt 文档控件中阅读。

`scripts/desktop_acceptance.py` 另外在真实 macOS Cocoa 窗口中显示几何、工艺、分析、文档四个页面，确认 1080×720 最小窗口可用、六组真实光谱正常读取，且未修改正式工作区配置。修正了主机深色模式导致部分原生控件配色不一致的问题。

截图和记录：`artifacts/desktop-geometry.png`、`desktop-process.png`、`desktop-analysis.png`、`desktop-docs.png`、`desktop-acceptance.json`。旧浏览器操作界面及验收脚本已移除，原网页服务已停止。

## 实际研究数据接入

自动识别六组已有处理光谱：五组 O-band 的 case_A–case_E，以及标准 C-band spectra。读取错误为零。原生图形控件、CLI 和导出共享同一 plotting 模块。文件只读，采样结果保留源文件 SHA256 和检测参数。

## 仍需工作站验收

本次只用录制式 session 验证适配器的对象、材料、米制顶点和高度；没有启动 lumapi、使用商业许可证或运行 FDTD。尚未验收实际材料库、BOX / 包层、三维侧壁、模式注入、功率归一化、网格 / 时间收敛、制造规则、真实器件匹配与批处理恢复。

下一阶段入口为 `examples/windows_geometry.py` 和接口文档中的 GeometrySession。完整仿真功能应在 Windows 授权工作站通过直波导与标准微环基准后加入。
