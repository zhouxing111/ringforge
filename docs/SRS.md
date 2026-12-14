# SRS 与需求追踪 · v0.4.0 Desktop

| ID | 需求与验收 | 实现 | 自动验证 |
| --- | --- | --- | --- |
| FR-001 | 工艺可编辑，保存后恢复，Slab=Si−etch | models/config/storage/server | test_config_storage.py、test_api.py |
| FR-002 | 圆周与解析 2πR 相对误差小于 3×10⁻⁵（512 点） | geometry | test_geometry.py |
| FR-003 | 椭圆轴比、法向偏移与曲率符合定义 | geometry | test_geometry.py |
| FR-004 | 变宽耦合点为 Wc，左右最大为 Wc+ΔW | geometry | test_geometry.py |
| FR-005 | 拒绝自交、内外边界非法关系与曲率偏置过大 | geometry | test_geometry.py |
| FR-006 | 原生控件输入更新几何与截面，显示结构检查，拒绝过期任务结果 | desktop/plotting | test_desktop.py |
| FR-007 | 几何 JSON 为米制且带完整参数和配置指纹 | exports/desktop/session | test_desktop.py、test_api.py |
| FR-008 | CSV 单位、列、符号显式指定，保留来源哈希 | datasets | test_analysis.py |
| FR-009 | 检测采样谐振并标记欠分辨 Q | analysis | 解析合成谱对照 test_analysis.py |
| FR-010 | 原生 UI/CLI 共用绘图，SVG/PNG/PDF 可导出 | plotting/cli/desktop | test_desktop.py、test_api.py |
| FR-011 | 快照配置与几何同事务保存，相同配置去重 | storage | test_config_storage.py |
| FR-012 | 名义参数不变，实际 gap=g−CD+Δg | geometry | test_geometry.py |
| FR-013 | 工作站适配器使用米制坐标且无隐式 run | backends | test_backend.py，真实工作站待验收 |
| FR-014 | 默认启动原生桌面窗口，不导入 FastAPI、Uvicorn 或 WebView | desktop/cli | test_desktop.py |
| FR-015 | 原生菜单、文件导入、缩放平移、关闭时未保存保护 | desktop | test_desktop.py + Cocoa 平台实测 |
| FR-016 | 圆 / 椭圆 / 跑道与等宽 / 分段弧长变宽独立，保留旧配方 | paths/geometry/models | test_benchmarks.py、test_geometry.py |
| FR-017 | 六组 C 波段等周长基准，可预览载入和保存派生设计 | benchmarks/library/desktop | test_benchmarks.py、test_desktop.py |
| FR-018 | 导出 42 几何工况，不覆盖结果，明确未运行 FDTD | benchmarks/cli | test_benchmarks.py + CLI 实际导出 |
| FR-019 | 冻结任务输入和版本，串行执行，失败 / 中断可重试且保留历史 | jobs/solver_worker | test_jobs.py |
| FR-020 | 专属可见 FDTD 会话，模板冻结、对象预检与自动几何 / 源 / 监视器更新 | solver_worker | 录制式 API 测试；真实 Windows 待验收 |
| FR-021 | 原生连接、入队、开始、当前项完成后停止、日志与有效结果刷新 | desktop/queue_page | test_desktop.py；真实许可证待验收 |
| FR-022 | 四因素五水平 L25；每水平 5 次，每对组合 1 次，名义工况包含在 25 组中 | experiments/models | test_orthogonal.py |
| FR-023 | 25/150 工况参数预览、逐因素误差、单位转换、导出和同事务入队 | desktop/orthogonal_dialog、jobs | test_desktop.py、test_orthogonal.py |
| FR-024 | 队列、配置和结果保留正交批次、行号、排序及偏差 | models/solver_worker | test_jobs.py |
| NFR-001 | 安装包包含默认配置、Qt 界面、图标与本地文档 | pyproject | wheel 构建与内容检查 |
| NFR-002 | 字段、有限值、物理关系与 HTTP 错误明确 | models/server | test_api.py、test_config_storage.py |
| NFR-003 | 版本冲突拒绝覆盖；原子保存无残留临时文件 | storage | test_config_storage.py |
| NFR-004 | 只读发现不覆盖历史文件；跨源写入拒绝 | datasets/server | test_analysis.py、test_api.py |

几何检查和合成谱对照属于软件与算法验证；真实器件、模式、材料与工艺验证尚未完成。没有把覆盖率或工业认证作为已达成结论。
