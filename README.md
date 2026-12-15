# RingForge

**简体中文** | [English](README.en.md)

**微环谐振器设计、FDTD 自动仿真与光谱分析。**

RingForge 把微环参数化建模、工况生成、仿真排队和结果分析放进同一个桌面应用。你可以从一个设计开始，比较不同形状和线宽分布，再沿用已有的 Lumerical 工程批量仿真，整理各组设计的 Through / Drop 光谱。

`v0.6.0` · 原生桌面应用 · Python 3.11+ · [MIT License](LICENSE)

[下载 Windows 版](https://github.com/zhouxing111/ringforge/releases/latest) · [安装与启动](#安装与启动) · [使用流程](#使用流程) · [文档](#文档)

![变宽椭圆微环的参数设置与几何预览](docs/images/ringforge-geometry.png)

## 主要功能

- **工艺与光学配置。** 查看和修改顶硅厚度、刻蚀深度、扫描波段等参数，自动计算 Slab 厚度；连接 FDTD 后从模板读取材料和 BOX 信息。
- **参数化几何。** 支持圆形、椭圆形和跑道形，以及等宽、分段弧长变宽。编辑尺寸后查看俯视图、截面和线宽曲线，检查边界、间隙与曲率。
- **非均匀线宽 LHS。** 固定上下耦合区线宽与平台长度，在界面设置弯曲区最粗线宽、过渡指数范围和组数，生成 1–128 个名义型号。逐行预览几何与线宽曲线，再整批归档入队。
- **型号与误差扫描。** 用参数起止值和步长生成名义型号，再为每个型号展开全组合或 L25 误差工况，实时查看任务总数。
- **容差工况生成。** 按半径、耦合间隙、环线宽、刻蚀深度四个因素生成 L25 正交工况，预览实际尺寸，批量导出或加入队列。
- **FDTD 自动排队。** 基于适配后的 `.fsp` 模板生成结构、调整光源与监视器、串行运行任务，保存独立工程和光谱。支持本轮结束后停止、失败记录和重试。
- **光谱比较与导出。** 导入仿真或测量 CSV，对比 Through / Drop 曲线，识别谐振并计算 FSR、采样 Q，导出图表和分析记录。
- **设计与结果追溯。** 保存配置和设计快照，记录任务参数、工况编号、模板指纹与软件版本，便于重新载入和比较。

几何设计和已有光谱分析可以独立使用。运行自动仿真需要同机安装的 Lumerical FDTD、有效许可证和经过适配的基准工程。

## 安装与启动

### Windows

从 [Releases](https://github.com/zhouxing111/ringforge/releases/latest) 下载 **`RingForge.exe`**，双击运行，无需另外安装 Python。首次启动会创建 `Documents/RingForge` 工作区。

如果要运行 FDTD，请将 RingForge 放在安装了 Lumerical FDTD 的 Windows 工作站上。单文件版可以直接启动自己的仿真工作进程，首次接入按下文配置模板即可。

### 从源码运行

需要 Python 3.11 或更高版本。macOS 和 Linux 目前通过源码运行；使用 `lumapi` 时，还需确认 Python 版本与所安装的 Ansys 版本兼容。

```bash
git clone https://github.com/zhouxing111/ringforge.git
cd ringforge
python -m venv .venv
```

macOS / Linux：

```bash
.venv/bin/python -m pip install -e .
.venv/bin/ringforge desktop --workspace .
```

Windows PowerShell：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\ringforge-desktop.exe --workspace .
```

## 使用流程

### 1. 设置工艺并建立几何

在「工艺与仿真配置」中设置截面、光学和仿真参数。初始截面为 **220 nm 顶硅、130 nm 刻蚀、90 nm Slab**，其中 Slab 由顶硅厚度减去刻蚀深度得到。默认扫描 **C 波段 1530–1565 nm**，参考中心波长 **1550 nm**，目标模式 **TE0**。

在「几何工作台」选择中心线形状和线宽分布，输入半径、间隙、总线宽度等参数。可以从内置的六组等周长基准开始：

| 中心线形状 | 等宽 | 非均匀线宽 |
| --- | --- | --- |
| 圆形 | D01 | D02 |
| 椭圆形 | D03 | D04 |
| 跑道形 | D05 | D06 |

六组中心线周长均约为 **50.2655 µm**。等宽设计为 450 nm，变宽设计为 450–750 nm；跑道形只在弯道增宽，直段保持 450 nm。载入后可修改参数，保存为自己的设计。尺寸和线宽公式见[基准设计文档](src/ringforge/guide/benchmarks.md)。

### 2. 生成需要比较的工况

设计非均匀圆环或椭圆环时，打开「项目 → 非均匀线宽 LHS」，设置固定耦合区线宽、平台长度、最粗线宽范围和过渡指数范围，选择组数与随机种子。点击「LHS 生成并检查」，逐行查看几何和线宽曲线，确认后保存批次并入队。最大线宽变化率可设置；任一型号检查失败时整批停止生成，不静默剔除样本。详细定义见 [LHS 使用说明](src/ringforge/guide/width_lhs.md)。

![固定耦合区线宽与 32 个 LHS 名义型号预览](docs/images/ringforge-width-lhs.png)

规则网格参数扫描可使用「型号与误差范围扫描」：先定义名义型号范围，再配置每型号的误差范围与步长。详见[扫描与数据归档](src/ringforge/guide/sweeps.md)。

只比较名义设计时，可以将当前设计或六组基准直接入队。研究四个参数的误差时，在「仿真队列」或项目菜单打开「L25 正交工况」（Ctrl+L）：

1. 设置半径、耦合间隙、环线宽和刻蚀深度的名义值。
2. 设置每个因素的五个偏差水平，默认 **−5、−3、0、+3、+5 nm**。
3. 生成预览，核对偏差和实际尺寸，再导出或整批入队。

每个设计生成 **25 组**，六组基准分别生成则共 **150 组**。全零偏差的名义工况已包含在 25 组内。半径名义值使用 µm，偏差统一使用 nm，由软件换算；各因素的误差范围可以单独修改。线宽默认只作用于环，也可选择环与总线同步改变。

![L25 参数设置与 25 组工况预览](docs/images/ringforge-l25.png)

导出包含 CSV 工况表、JSON 配置和米制几何包。入队会冻结每项任务的参数，后续编辑不会改变已排队任务。生成或导出工况后，仍需连接求解器并点击开始才会运行。排序、随机种子及正交表定义见 [L25 使用说明](src/ringforge/guide/orthogonal.md)。

### 3. 连接模板并运行 FDTD

首次使用时，准备一个已经手动跑通的 `.fsp` 工程副本，按接入说明整理可替换几何组、FDTD 区域、模式光源和 Through / Drop 功率监视器。

在「仿真队列」选择 Ansys API 目录、基准工程和对象名称，完成模板核对后点击「连接 FDTD」。RingForge 会打开并管理自己的可见 FDTD 会话，读取材料和 BOX 信息，并生成预检工程。连接成功后，点击「开始排队运行」。

软件按队列顺序为每项任务生成结构、更新光源与监视器、设置扫描并运行，随后保存独立工程和返回光谱。原始模板保留不变，结果按 `data/批次/型号/工况/` 归档，数据根目录可自行选择；原有 `results/任务ID/` 结果仍可读取。模板适配完成后，每组任务无需再手动打开工程或点击 Run。

队列支持 Shift 连选、Ctrl 多选、Delete 移除和清空队列，保留已归档配置与结果，并保护正在运行的任务。

![六组微环设计已加入 RingForge 仿真队列](docs/images/ringforge-queue.png)

*图中六项任务均为待运行状态，尚未连接求解器。*

需要暂停时，选择「本轮结束后停止」；当前任务导出完成后，剩余项保留待运行。对象约定、自动修改范围和失败恢复方式见 [FDTD 自动仿真说明](src/ringforge/guide/fdtd_queue.md)。

### 4. 比较光谱并导出结果

在「数据分析」选择仿真返回的光谱，或导入已有 CSV。非标准文件可以指定波长列、Through / Drop 列、单位和功率方向。

多组数据共用同一套绘图与分析函数，可以叠加比较曲线、切换线性功率或相对 dB、设置显示波长范围，并查看谐振、FSR 和采样 Q。图形可导出 **SVG、PNG、PDF**，分析记录可导出 **CSV、JSON**。来源与指纹随记录保留，便于找到对应的数据和设计。

## Python 接口与批量导出

脚本和桌面应用使用同一套几何模块。下面的例子载入 D06 基准，生成统一的几何输出：

```python
from ringforge.benchmarks import pilot_config
from ringforge.geometry import generate_geometry

project = pilot_config("D06")
geometry = generate_geometry(project.geometry)
# geometry 中的坐标单位为米。
```

命令行可以导出基准或正交工况：

```bash
# 六组基准，每组包含名义值和六个制造扰动，共 42 组几何案例
ringforge benchmarks --output artifacts/benchmarks

# 按项目配置生成 25 组 L25 工况
ringforge orthogonal --config project.yaml --output artifacts/l25

# 对六组基准分别生成 L25，共 150 组
ringforge orthogonal --config project.yaml --pilot --output artifacts/six_shapes_l25
```

这些命令只生成配置和几何文件。运行前先激活安装环境，或使用 `.venv` 内的 `ringforge`。配置格式、几何输入输出和自定义模块接入见[接口文档](src/ringforge/guide/interfaces.md)。

## 当前范围与后续计划

FDTD 自动化目前面向 **Windows 同机工作站**，实际模板兼容性、模式和网格 / 时间收敛需要在工作站上验收。首次接入先验证一个标准环，再扩展到批量任务。光谱中的 Q 为采样估计，不能替代收敛验证后的 Loaded Q。

几何目前支持等宽和固定分段变宽。任意位置的线宽控制、通用批量设计导入仍在规划中，[批量导入格式方案](docs/GEOMETRY_IMPORT_V2.md)是草案。后续还计划加入更完整的工艺容差分析、性能预测、逆向设计和 GDSII 导出。

## 文档

- [快速入门](src/ringforge/guide/quickstart.md)
- [六种基准设计与制造扰动](src/ringforge/guide/benchmarks.md)
- [L25 正交工况生成、预览与入队](src/ringforge/guide/orthogonal.md)
- [FDTD 模板与自动仿真](src/ringforge/guide/fdtd_queue.md)
- [Python 接口、数据格式与导出](src/ringforge/guide/interfaces.md)
- [软件架构](src/ringforge/guide/architecture.md) · [验证记录](docs/VALIDATION.md) · [更新日志](CHANGELOG.md)

## 参与开发

欢迎通过 [Issues](https://github.com/zhouxing111/ringforge/issues) 反馈问题、讨论需要的功能，也欢迎提交改进。复现问题时，附上版本、操作步骤和可以分享的最小示例，会更方便定位。

开发环境与检查方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

RingForge 使用 [MIT 许可证](LICENSE)。Lumerical 和代工厂 PDK 需单独获取；本仓库不附带商业求解器或 PDK。
