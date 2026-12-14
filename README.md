# RingForge

**简体中文** | [English](README.en.md)

**微环谐振器设计、FDTD 自动仿真与光谱分析。**

`v0.4.1` · 原生桌面应用 · Python 3.11+ · [MIT License](LICENSE)

[下载 Windows 版](https://github.com/zhouxing111/ringforge/releases/latest) · [开始使用](#开始使用) · [FDTD 接入](src/ringforge/guide/fdtd_queue.md) · [文档](#文档)

![白底 Material 风格的 RingForge 变宽椭圆微环设计](docs/images/ringforge-geometry.png)

RingForge 把微环建模、仿真排队和光谱分析放进同一个桌面窗口。调整尺寸时，可以直接看到器件轮廓和线宽变化；设计确定后，可以沿用已经跑通的 Lumerical 工程批量运行，再比较不同设计的 Through / Drop 光谱。

我们希望把反复修改结构、调整监视器和整理结果的时间省下来，让研究者更容易比较几何形状、线宽分布和工艺偏差的影响。几何设计和已有光谱分析可以独立使用，无需安装商业求解器。

## 可以做什么

- **设计微环。** 支持圆形、椭圆形和跑道形，可分别设置中心线与线宽分布。修改半径、直段长度、波导宽度和耦合间隙，预览俯视图、截面及线宽曲线，并检查边界、实际间隙和曲率。
- **自动批量仿真。** 通过 Lumerical Python API（`lumapi`）使用适配后的 `.fsp` 模板，自动生成结构、调整光源与监视器、依次运行任务，保存独立工程和光谱。支持当前任务结束后停止、失败记录和重试。
- **分析光谱。** 导入仿真或测量得到的 CSV，对比 Through / Drop 曲线，识别谐振，计算 FSR 和采样 Q。支持线性功率、相对 dB 显示，以及 SVG、PDF、PNG、CSV 和 JSON 导出。
- **研究工艺偏差。** 调整线宽、顶硅厚度和刻蚀深度，查看对应的实际几何、耦合间隙与 Slab 厚度。保存设计后，可以随时重新载入和比较。

FDTD 自动化目前面向 **Windows 本地工作站**。执行接口已实现，实际模板兼容性与网格、时间收敛仍在验证中；首次使用请先验证一个标准环，再扩展到批量任务。光谱中的采样 Q 用于初步比较，不等同于已收敛的 Loaded Q。

## 六种典型微环设计

内置六组等周长设计，可直接载入、修改和导出，用来比较形状与线宽分布。

| 中心线形状 | 等宽 | 非均匀线宽 |
| --- | --- | --- |
| 圆形 | D01 | D02 |
| 椭圆形 | D03 | D04 |
| 跑道形 | D05 | D06 |

六组中心线周长均为约 **50.2655 µm**。等宽设计为 450 nm，变宽设计为 450–750 nm；跑道形只在弯道增宽，直段保持 450 nm。

默认工作在 **C 波段，1530–1565 nm，参考中心波长 1550 nm，TE0 模式**，可按研究需要修改。结合六个制造扰动工况，可导出 **42 组几何案例**；导出几何不会自动运行这 42 组 FDTD。尺寸、线宽公式和工况说明见[基准设计文档](src/ringforge/guide/benchmarks.md)。

## 开始使用

客户端采用白底 Material 风格，提供图标导航、参数卡片和可缩放绘图。界面约定与主题入口见[桌面视觉说明](docs/DESIGN.md)。

### L25 正交工况

在仿真队列打开「L25 正交工况」，设置半径、耦合间隙、环线宽和刻蚀深度的名义值及误差水平。默认偏差为 **−5、−3、0、+3、+5 nm**，一个设计自动生成 **25 组**，六种基准形状可分别生成，共 **150 组**。

先预览偏差和实际参数，再选择导出 CSV / JSON / 几何包，或一次加入仿真队列。25 组中已经包含全零名义工况。每个因素的误差可单独设置，线宽也可选择同步改变总线。步骤、单位和正交表定义见 [L25 使用说明](src/ringforge/guide/orthogonal.md)。

![L25 参数设置与 25 组工况预览](docs/images/ringforge-l25.png)

### Windows：下载后直接运行

从 [Releases](https://github.com/zhouxing111/ringforge/releases/latest) 下载 **`RingForge.exe`**，双击运行，无需另外安装 Python。首次启动会创建 `Documents/RingForge` 工作区。

要运行 FDTD，还需要在同一台 Windows 电脑上安装 Lumerical FDTD、配置有效许可证，并准备适配后的 `.fsp` 模板。单文件版可直接启动自己的仿真工作进程，无需为队列额外配置 Python 环境。

### 从源码安装

需要 Python 3.11 或更高版本。macOS 和 Linux 目前通过源码运行；使用 `lumapi` 时，请同时确认 Python 与所安装的 Ansys 版本兼容。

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

## 从一个设计到一组结果

1. **设置参数。** 选择几何、线宽分布及扫描波段，预览结构。FDTD 连接后会从模板读取材料、BOX 等工艺信息。
2. **加入队列。** 将当前设计或六组示例加入仿真队列。每个任务保留入队时的参数，后续编辑不会改变它。
3. **连接并运行。** 指定 Ansys API 目录、基准工程和对象名称，完成预检后点击开始。软件自动打开并复用自己的可见 FDTD 会话。
4. **比较与导出。** 在数据分析页查看返回光谱，比较谐振和 FSR，导出需要的图表与数据。

![六组微环设计已加入 RingForge 仿真队列](docs/images/ringforge-queue.png)

*图中六项任务均为待运行状态，尚未连接求解器。*

模板只需适配一次，之后每组设计的几何、光源、监视器和仿真区域由软件更新。原始模板保留不变，结果写入各自的任务目录。具体对象约定和首次接入步骤见 [FDTD 自动仿真说明](src/ringforge/guide/fdtd_queue.md)。

## 脚本与批量处理

桌面界面之外，也可以在 Python 脚本中使用同一套几何函数：

```python
from ringforge.benchmarks import pilot_config
from ringforge.geometry import generate_geometry

project = pilot_config("D06")
geometry = generate_geometry(project.geometry)
# geometry 中的坐标单位为米。
```

批量导出六组基准及其 42 个几何工况：

```bash
ringforge benchmarks --output artifacts/benchmarks
```

命令行示例需先激活安装环境，或使用 `.venv` 内的 `ringforge`。更多输入输出约定见[接口文档](src/ringforge/guide/interfaces.md)。

## 接下来

当前的重点是完成真实 FDTD 工作站与标准器件验证。随后逐步加入任意位置的线宽控制、通用批量设计导入和更完整的工艺容差研究。性能预测、逆向设计和 GDSII 导出也在规划中。

## 文档

- [快速入门](src/ringforge/guide/quickstart.md)
- [六种基准设计与制造扰动](src/ringforge/guide/benchmarks.md)
- [L25 正交工况生成、预览与入队](src/ringforge/guide/orthogonal.md)
- [FDTD 模板与自动仿真](src/ringforge/guide/fdtd_queue.md)
- [Python 接口、数据格式与导出](src/ringforge/guide/interfaces.md)
- [批量设计导入方案（草案）](docs/GEOMETRY_IMPORT_V2.md)
- [软件架构](src/ringforge/guide/architecture.md) · [开发与验证记录](docs/VALIDATION.md) · [更新日志](CHANGELOG.md)

## 参与开发

欢迎通过 [Issues](https://github.com/zhouxing111/ringforge/issues) 反馈问题、讨论需要的功能，也欢迎提交改进。复现问题时，附上版本、操作步骤和可以分享的最小示例，会更方便定位。

开发环境与检查方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

RingForge 使用 [MIT 许可证](LICENSE)。Lumerical 和代工厂 PDK 需单独获取；本仓库不附带商业求解器或 PDK。
