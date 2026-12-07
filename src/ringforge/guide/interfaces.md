# 输入输出与模块接入

当前运行接口为 Geometry 1.0，支持圆 / 椭圆 / 跑道、等宽与固定分段正弦变宽。任意位置控制点及通用 CSV 批量导入见工作区 `docs/GEOMETRY_IMPORT_V2.md` 和 `examples/design_batch_v2/`；其状态为 2.0-draft.1，尚未接入客户端，不能作为光谱 CSV 导入。

## 配置输入：ProjectConfig 1.0

Python、CLI、原生客户端共同使用 Pydantic 模型。未知字段、非有限值和不一致截面被拒绝。配置带 schema_version；字段名带 nm、um 等单位，几何输出一律采用 SI。Slab 为计算属性，不能作为输入字段。

```python
from ringforge.config import default_config, load_config
from ringforge.models import ProjectConfig
from pathlib import Path

project = default_config()
project = load_config(Path("project.yaml"))
project = ProjectConfig.model_validate(payload)
# 用于序列化和重新读取，排除计算属性：
payload = project.input_dict()
```

## 几何定义

圆 / 椭圆中心线为 c(θ)=(ρR cosθ, R sinθ)，ρ=axis_ratio，R=radius_um；外法向为 n=(R cosθ, ρR sinθ) 的单位向量。跑道由上下水平直段和左右半圆弯道组成，radius_um 是弯道半径，straight_length_um 是每条直段长度，axis_ratio 必须为 1。

width_mode 独立于中心线 shape：

| 模式 | 规则 |
| --- | --- |
| uniform | w=Wc，delta_width_nm 必须为 0 |
| segment_sine | w=Wc+ΔW·sin(πt)^(2p)；圆 / 椭圆的两个半环分别使用真实弧长 t，跑道仅两个弯道使用该规则、直段保持 Wc |
| legacy_theta | 旧版 w=Wc+ΔW·\|cosθ\|^(2p)，沿用 shape=width_modulated，不支持跑道 |

Wc=width_nm、ΔW=delta_width_nm、p=shape_factor。内边界 c−wn/2，外边界 c+wn/2。所有新模式从上方中点逆时针定义弧长。sampling_mode=arclength 显式选择真实弧长采样；segment_sine 总是使用弧长采样。auto 下的普通等宽圆 / 椭圆及旧版角度配方保留从正 x 轴起始的均匀角采样。

不重复闭合端点。跑道形在基础 samples 网格外插入直弯接点，因此输出长度可能大于 samples；下游须读取实际数组长度。解析周长与折线周长分别报告，六组基准统一使用 arclength 保证每对结构中心线一致。

总线内侧边缘放在外轮廓 y 包络之外 g 处；总线长度等于外轮廓 x 跨度加两端外延。间隙校验使用离散轮廓的真实多边形距离，曲率使用中心线解析公式。周长由闭合折线计算，有采样误差，增加 samples 可验证收敛。

## 几何输出：Geometry 1.0

```python
from ringforge.geometry import generate_geometry, apply_process_bias

effective = apply_process_bias(project)
geometry = generate_geometry(effective.geometry)
# geometry["coordinate_unit"] == "m"
```

| 字段 | 内容 |
| --- | --- |
| centerline | N×2 中心线，米 |
| inner_boundary / outer_boundary | N×2 内外边界，米，不重复首点 |
| width_profile_m / curvature_per_m | 局部宽度与中心线曲率 |
| arclength_m / arclength_origin | 与中心线对齐的累计弧长，及 upper_midpoint 或 positive_x 起点 |
| segment_names | 与样本对齐的半环 / 直段 / 弯道名称 |
| ring_polygons | 两个简单半环多边形，避免求解器对孔洞的歧义 |
| bus_polygons | 两条总线的矩形顶点 |
| ports | input / through / drop / add 的平面位置，米 |
| metrics | perimeter_um 为折线周长，analytic_perimeter_um 为解析周长，另含 discretization_length_error_um、sample_count、min_gap_nm 等 |
| validation | 几何检查结果，工艺 DRC 始终标为 unverified |

两个半环在端面共边，不重叠占据面积。所有轮廓均在原点居中，x 为传播总线方向；下侧左端为输入、下侧右端为 Through，上侧左端为 Drop、右端为 Add。端口只是坐标契约，未创建模式源或监视器。

## 接入自定义几何

中心线路径在 paths.py 中生成统一 PathFrame：参数、中心线、外法向、曲率、真实弧长及分段局部坐标；sample_width 独立生成线宽。geometry.py 负责边界、总线、拓扑和输出。generate_centerline、generate_width_profile、generate_boundaries、generate_bus、calculate_curvature 保留为公共函数；跑道的参数数组为米制弧长，圆 / 椭圆为弧度，调用时须与当前 shape 对应。

新增 shape 时扩展 GeometryConfig 的枚举和一致性检查、paths.py 的路径帧、前端选项及数值测试。新增线宽规则时扩展 width_mode 和 sample_width，不复制路径公式。绘图通过 render_geometry / render_width_profile 接入。六组基准使用 pilot_config("D01") 等工厂，批量几何导出使用 export_pilot(Path(...))，详情见「C 波段基准库」。

求解器、存储和绘图只消费统一的 Geometry 输出，不应复制几何公式。新结构必须验证：中心线定义、轮廓闭合、自相交、孔洞包含关系、间隙、曲率和采样收敛。需要非平面器件时应升级 schema，而不是静默改变坐标含义。

## Windows / Lumerical 输入接口

安装本项目，设置 Ansys 安装路径对应的 LUMAPI_PATH。版本号和安装路径由实际工作站决定，不使用硬编码的某一版本目录。

```powershell
$env:LUMAPI_PATH = 'C:\Program Files\Lumerical\YOUR_VERSION\api\python'
.\.venv\Scripts\python.exe examples\windows_geometry.py `
  --input geometry.json --output ring_geometry.fsp --show
```

输入必须是前端「坐标 JSON」或 CLI geometry --output geometry.json 导出的完整包，包含 config、config_hash、effective_config 和 geometry。先在前端填入工作站材料库中的芯层材料名称并确认侧壁角；适配器明确拒绝未确认侧壁和非 90° 侧壁。示例以名义配置重建实际几何并检查指纹，防止使用不一致的缓存轮廓。跨平台坐标比较采用极小浮点容差，允许数学库末位舍入差异。

```python
from ringforge.backends import LumericalGeometryAdapter

# session 是已打开、处于 Layout 模式且有许可证的 lumapi.FDTD 实例。
adapter = LumericalGeometryAdapter()
receipt = adapter.build(session, geometry, effective.process)
```

适配器通过 addpoly、addrect、set 创建硅环、两条总线和残余 Slab，接收米制顶点。它不设置 BOX、上包层、仿真区域、光源、端口监视器或网格，也不调用 run。几何导出不是可运行的完整电磁仿真模型。

自动运行入口已加入「仿真队列」：jobs.py 冻结参数与任务状态，solver_worker.TemplateRunner 读取已适配的完整 FSP 模板，调用几何适配器后自动定位源 / 监视器，设置扫描并运行。solver_worker.serve 通过独立进程接收 connect / run / shutdown JSON 行消息，返回连接、批次和任务事件；停止调度通过工作区 stop-after-current 文件在任务间生效。原几何示例脚本保持只建模行为。

模板契约、具体自动修改范围及结果文件见「FDTD 自动排队接入」。生产执行需要 Windows 授权工作站；本地只完成录制式 API 和 UI 测试。结果同时记录 solver_version、config_hash、template_sha256、原始功率、符号约定及未验证的收敛状态；不能仅以求解器返回作为物理通过条件。

## 光谱输入与分析输出

自动扫描 CSV 需要 wavelength_nm，加上 through_T / through_export_raw / through，以及 drop_forward_T / drop_forward_sign_corrected / drop 中至少一列。默认仅使用已为正向功率的列，原始负向列不得自动修正。

非标准文件使用导入对话框指定列。线性值不得为负；dB 按 10^(x/10) 转换，不支持场幅 dB 或 dBm 的隐式解释。ImportSpec 的 drop_sign=-1 只用于线性 Drop。每组 Spectrum 记录相对来源路径、SHA256、波长数组与功率通道。

```python
from ringforge.datasets import DatasetCatalog
from ringforge.analysis import analyze_spectrum, AnalysisOptions
from ringforge.plotting import render_spectra, PlotOptions

catalog = DatasetCatalog(Path("."))
spectrum = catalog.get("DATASET_ID")
metrics = analyze_spectrum(spectrum, AnalysisOptions(min_separation_nm=6))
svg = render_spectra([spectrum], PlotOptions(scale="relative_db"))
```

FSR 来自按波长排序的检测峰间距。最小间隔在波长坐标上筛选，适用于非均匀采样。FWHM 使用 scipy.signal 的半显著度宽度，不是 Lorentzian 拟合；小于五个采样间隔或接近边界的谱线标为 under_resolved。Loaded Q、绝对 ER / IL 保持 null。结果同时记录软件版本、数据 SHA256 和检测参数。

relative_db 对每条通道的完整光谱最大值归一化；绘图窗口不会改变参考最大值或检测结果。线性图明确标记归一化未验证。

## 原生客户端接入

desktop/session.py 的 DesktopSession 管理工作区、编辑配置、修订指纹与文件导出；它不依赖 Qt 或 HTTP。控件通过 change(section, key, value) 更新待验证配置，通过 validated() 获取 ProjectConfig，通过 save(snapshot=True) 持久化并归档。

desktop/application.py 编排原生窗口，desktop/pages.py 定义编辑与分析页面，desktop/widgets.py 提供 SVG 画布和后台任务。新增页面应通过会话调用公共领域函数，耗时计算放入 Task，不在控件代码中重复几何或性能计算。

## 可选 HTTP 数据接口

此接口用于开发者脚本，需安装 .[api] 后显式运行 ringforge api。它不提供网页界面，不是桌面客户端的运行依赖。

| 方法与路径 | 输入 / 输出 |
| --- | --- |
| GET /api/project | 配置、修订指纹、派生 Slab、就绪状态 |
| PUT /api/project | {config, revision}，并发冲突返回 409 |
| POST /api/geometry | {config, view, centerline} → geometry、SVG、实际配置 |
| POST /api/geometry/export?format=json | 相同输入 → 完整几何包；另支持 svg/png/pdf |
| POST /api/designs | ProjectConfig → design_id |
| GET /api/designs | 快照列表 |
| GET /api/datasets | 数据集摘要及读取错误 |
| POST /api/datasets/import | ImportSpec → 数据集摘要 |
| POST /api/analysis | {dataset_ids, options, plot} → 分析记录及 SVG |
| POST /api/analysis/export?format=csv | 同一输入 → 谐振 CSV；另支持 json/svg/png/pdf |

可选服务只绑定 127.0.0.1，单进程运行；拒绝跨源写入与外部 Host。HTTP JSON/CSV 导入设置请求大小上限。桌面客户端直接调用 Python 模块，不开启此服务。
