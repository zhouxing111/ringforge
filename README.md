# RingForge · 微环研究基础设施

一个采用 **PySide6 / Qt 原生桌面界面**的 Python 科学计算工具，提供微环参数配置、模块化几何生成与校验、光谱分析和文件导出。当前版本 **0.3.1 Desktop / Phase 0**。

## 现在可以使用

默认工作波段为 **C-band：1530–1565 nm，中心波长 1550 nm，TE0**，可在客户端的「工艺与仿真配置 → 光学」中修改。历史数据保留原始波长与波段，不随项目默认配置重写。

- **工艺配置**：查看和修改工艺、光学与 FDTD 运行意图；Slab 自动计算；未知工艺信息保留为空。保存采用校验、原子写入和版本冲突检测。
- **几何工作台**：圆、椭圆、跑道形，中心线与线宽分布独立设置；等宽或分段弧长正弦变宽；结构、截面与线宽曲线预览；实际间隙、边界拓扑与曲率检查。
- **C 波段基准库**：工具栏「基准几何库」载入 D01–D06 六组等周长对照，手动编辑并保存派生设计；CLI 可导出 42 个几何工况及可追溯清单。
- **设计快照**：配置指纹、软件版本和实际几何作为同一条 SQLite 记录保存；可重新载入。
- **数据分析**：发现已有标准光谱 CSV；导入新 CSV 并指定列、单位与 Drop 方向；多光谱对比、波长窗口、相对 dB、谐振采样分析。
- **桌面客户端**：独立窗口、原生菜单和文件对话框；支持切换工作区、快捷键、缩放平移、离线文档和未保存修改保护。直接调用本地计算模块，不启动服务器、不使用浏览器或 WebView。
- **统一绘图**：桌面、CLI、Python API 均调用 `ringforge.plotting`，导出 SVG / PNG / PDF，分析记录可导出 JSON / CSV。
- **Windows 几何适配**：将统一的 SI 坐标交给工作站 `lumapi`；提供可检查的脚本和接口说明。
- **FDTD 仿真队列**：在 Windows 同机工作站连接经过一次性适配的 `.fsp` 模板；预检、冻结任务、串行运行、停止调度、失败记录、独立结果导出和统一分析。工作进程与 Qt 客户端分离，采用可见的专属 FDTD 会话。

**真实工作站与模板兼容性尚未验收。** 队列接口已实现并通过录制式 API 测试；真实执行需要 Windows 上有效的 lumapi、许可证与已适配模板。运行成功不等于通过模式、归一化与收敛验证；采样 Q 不是已收敛的 Loaded Q，几何检查不是代工厂 DRC。

## Windows 单文件版

从 [Releases](https://github.com/zhouxing111/ringforge/releases) 下载 `RingForge.exe`，双击即可运行，无需安装 Python。FDTD 队列可直接使用本程序作为工作进程，只需指定 Ansys `api\python` 目录和已适配的 `.fsp` 模板；首次运行会在「文档\RingForge」创建工作区。

## 启动

需要 Python 3.11+。建议为 Windows 求解器使用 Ansys 安装版本明确支持的 Python 解释器，并在工作站单独验证。

```bash
python -m venv .venv
# macOS / Linux
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/ringforge desktop --workspace .
```

Windows PowerShell：

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\ringforge-desktop.exe --workspace .
```

当前工作区可以双击 **RingForge.app**（macOS），或运行 **RingForge.command**。Windows 安装后双击 **RingForge.bat**，使用 pythonw 启动独立窗口。单独运行 `ringforge` 也会默认打开客户端。

`RingForge.app` 是当前源码工作区的启动器，依赖同目录 `.venv`，不是已经签名的独立分发包。重建启动器：`python scripts/create_macos_launcher.py`。Windows 启动器不要求浏览器或 Node.js。

## 命令行

```bash
ringforge doctor
ringforge init /tmp/ring.yaml
ringforge validate /tmp/ring.yaml
ringforge geometry /tmp/ring.yaml --output /tmp/ring.svg
ringforge geometry /tmp/ring.yaml --output /tmp/ring.json
ringforge benchmarks --output artifacts/cband_pilot_3x2
ringforge datasets --workspace .
ringforge analyze --workspace . --dataset DATASET_ID --output /tmp/ring-analysis
```

`init` 不覆盖现有配置。使用虚拟环境内的 `ringforge` 或先激活环境。

## Python API

```python
from ringforge.config import default_config
from ringforge.geometry import generate_geometry
from ringforge.plotting import render_geometry

project = default_config()
geometry = generate_geometry(project.geometry)
assert geometry["coordinate_unit"] == "m"
svg = render_geometry(geometry, project, fmt="svg")
```

## 文档与工程结构

- [快速入门](src/ringforge/guide/quickstart.md)
- [六组 C 波段基准、线宽规则与 42 工况导出](src/ringforge/guide/benchmarks.md)
- [一次性模板适配与 FDTD 自动排队运行](src/ringforge/guide/fdtd_queue.md)
- [输入输出、几何公式及 Windows 接入](src/ringforge/guide/interfaces.md)
- [架构、版本边界与扩展方法](src/ringforge/guide/architecture.md)
- [产品需求 PRD](docs/PRD.md)、[技术需求与验收 SRS / RTM](docs/SRS.md)、[架构决策 SDD](docs/SDD.md)
- [本地验收记录](docs/VALIDATION.md)
- [上传到 GitHub](docs/GITHUB_SETUP.md)
- [任意位置线宽及 CSV 批量导入协议设计](docs/GEOMETRY_IMPORT_V2.md)（2.0 草案；与已实现的六组基准接口不同）
- [批量输入包示例](examples/design_batch_v2/README.md)
- [Windows 建模脚本](examples/windows_geometry.py)

```text
src/ringforge/     正式软件、内置默认配置、界面和接口文档
tests/            几何、参数、分析、存储、原生桌面和可选 API 测试
examples/         Windows 工作站接入示例
docs/             PRD、SRS、架构与验收说明
.ringforge/       运行时配置、SQLite 设计记录、导入数据（不提交）
```

已有 `1118原始数据/`、`1130Cband标准微环/`、`analysis/`、`reports/` 保持原位，软件读取已有处理表，不运行或修改旧脚本。旧脚本仍可单独使用；新工作台不依赖它们的副作用。

## 验证与后续

```bash
python -m pytest
ruff check src tests examples scripts
ruff format --check src tests examples scripts
python -m build --no-isolation
```

下一阶段：用实际 `.fsp` 在 Windows 验收连接与模板映射，完成直波导校准、模式和网格 / 时间收敛，再执行六组物理基准及后续扰动实验。本项目采用 [MIT 许可证](LICENSE)；仓库没有包含 PDK 或商业求解器。

开发者需要 HTTP 数据接口时可额外安装 `.[api]`，手动运行 `ringforge api`。该可选服务只返回数据，没有网页操作界面；桌面客户端不依赖它。
