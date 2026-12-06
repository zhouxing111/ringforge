# SDD · 架构决策记录

详细架构见 [architecture.md](../src/ringforge/guide/architecture.md)，公式、数据协议与接入见 [interfaces.md](../src/ringforge/guide/interfaces.md)。

## ADR-001 · 单个本地应用

后续几何和批量输入的独立设计见 [GEOMETRY_IMPORT_V2.md](GEOMETRY_IMPORT_V2.md)。该草案将中心线与线宽解耦，提供版本化示例与只读协议校验器；不改变当前 Geometry 1.0 的运行行为。

根据用户明确的客户端要求，采用 Python + PySide6 / Qt Widgets 原生桌面架构。默认启动独立窗口，直接调用领域模块，无浏览器、WebView 或本地 HTTP 服务。原生菜单、文件对话框、可调整分隔面板和本地图形视图负责交互。FastAPI 仅保留为可选开发者数据接口，不包含网页界面。

## ADR-002 · 单一坐标与绘图来源

全部几何由 Python 引擎生成，输出 SI 多边形。Qt 的 QGraphicsView / QSvgRenderer 显示统一 Matplotlib SVG，支持缩放和平移；CLI 导出调用同一函数。生成与分析通过 QThreadPool 执行，Qt 信号在主线程更新控件，代次检查拒绝过期任务结果。

## ADR-003 · 研究目录与软件共存

现有研究材料只读，运行数据写入 .ringforge，包构建只包含 src/ringforge。当前没有重排或迁移原始数据。将来可以从本工作区提取独立软件仓库。

## ADR-004 · 暂不猜测求解器行为

求解器位于 Windows，当前机器未验证许可证、材料库和 lumapi。第一版提供注入式 GeometrySession 和不运行的建模示例。完整 FDTD 接入应在明确的工作站验收后加入，绝不生成演示光谱冒充求解结果。

## ADR-005 · 指标保持证据边界

历史数据含归一化与采样问题。自动分析保存采样估计、检测参数和源文件指纹；已验证 Loaded Q、绝对 ER 和 IL 保留 null。后续引入拟合与 QC 时应追加方法版本和验证证据。
