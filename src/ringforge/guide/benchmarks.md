# C 波段 3×2 基准几何库

客户端工具栏「基准几何库」或项目菜单 Ctrl+B 打开六组示例。点击一行查看结构和线宽曲线，选择「载入所选基准」后，可在几何工作台手动修改、保存快照和导出。载入采用完整的冻结基准配置，替换前会处理当前未保存的修改；内置模板不会被编辑覆盖。

## 六组设计

| ID | 中心线 | 线宽分布 | 尺寸 / µm |
| --- | --- | --- | --- |
| D01 | 圆形 | 等宽 450 nm | R=8 |
| D02 | 圆形 | 450–750 nm | R=8 |
| D03 | 椭圆形 | 等宽 450 nm | a=8.709269056，b=7.257724213 |
| D04 | 椭圆形 | 450–750 nm | 同 D03 |
| D05 | 跑道形 | 等宽 450 nm | 弯道 R=6.567605512，每条直段 L=4.5 |
| D06 | 跑道形 | 弯道 450–750 nm，直段 450 nm | 同 D05 |

六组解析中心线周长均为 P=2π×8=50.26548245743669 µm。椭圆轴比 a/b=1.2，使用第二类完全椭圆积分反解尺寸，避免将附件中的三位小数直接当作精确尺寸。跑道形满足 P=2πR+2L。多边形周长会略小于解析周长，界面同时报告离散误差。

光学配置统一改为 **C-band：1530–1565 nm，中心 1550 nm，TE0**。几何条件为顶硅 / 刻蚀 / Slab = 220/130/90 nm，总线宽 450 nm，上下间隙 180 nm。材料、包层、BOX 和侧壁角仍需在 Windows 工作站确认；这些模板的工艺状态为 provisional。

## 非均匀线宽的定义

每个增宽段内使用 W(t)=450+300·sin(πt)⁴ nm，0≤t≤1。配置对应 width_mode=segment_sine、width_nm=450、delta_width_nm=300、shape_factor=2。

- 圆和椭圆：从上方中点逆时针出发，以真实弧长将左右两个半环分别作为增宽段。上下耦合点为 450 nm，左右中点为 750 nm。椭圆不使用参数角代替弧长。
- 跑道形：左右半圆弯道各自应用公式，上下直段恒为 450 nm。直弯接点宽度连续且宽度斜率为零；中心线曲率仍由直线的 0 跳到圆弧的 1/R。

所有基准显式采用弧长采样，默认 1024 个基础样本。跑道形额外插入直弯接点，实际样本数以 metrics.sample_count 为准。等宽与变宽配对采用相同中心线样本。

## 批量导出与工况

```bash
ringforge benchmarks
ringforge benchmarks --output artifacts/cband_pilot_3x2
```

输出目录必须不存在或为空；不会覆盖已有实验结果。生成 6×7=42 个几何案例：

| 工况 | 唯一扰动 | 实际 Slab / nm |
| --- | --- | --- |
| P00 | 名义条件 | 90 |
| P01 / P02 | 总线宽 CD −10 / +10 nm | 90 |
| P03 / P04 | 刻蚀 −5 / +5 nm | 95 / 85 |
| P05 / P06 | 顶硅 −3 / +3 nm | 87 / 93 |

这些扰动用于探索，尚不是代工厂公差。CD 同时施加于环和总线，实际间隙为 180−CD nm；本套对称结构的环和总线中心线位置保持固定。刻蚀和顶硅扰动后 Slab 重新计算，不锁死为 90 nm。不同扰动不叠加。

```text
cband_pilot_3x2/
  manifest.json
  D01_Circular_Uniform/
    P00_Nominal/
      config.json
      geometry.json
      geometry_metrics.json
      geometry.svg
      width.svg
    P01_CD_Minus/ ...
  ... D06_Racetrack_Nonuniform/
```

config.json 为可独立恢复的完整 ProjectConfig；geometry.json 是现有 Windows 几何适配脚本可读取的米制坐标包。六个名义工况额外包含结构图和线宽图。manifest 保存设计 ID、工况、配置指纹、软件版本、指标和几何检查状态。

导出只生成几何，不运行 FDTD，也不生成光谱。manifest 明确记录 solver_executed=false、fdtd_validated=false。下一步先验证六个名义结构的模式、归一化及网格 / 时间收敛，再运行 36 个扰动案例。同周长并不保证具有相同 FSR 或 Q。

## Python 接入与可追溯性

```python
from pathlib import Path
from ringforge.benchmarks import pilot_config, export_pilot
from ringforge.geometry import generate_geometry

project = pilot_config("D06")
geometry = generate_geometry(project.geometry)
export_pilot(Path("artifacts/my_new_pilot"))
```

资源文件位于 ringforge/library/cband_3x2：shared.yaml 冻结公共条件，D01–D06.yaml 仅覆盖几何差异，manifest.json 定义设计和工况。配置中的 source_reference 记录 CBAND_PILOT_3X2/Dxx；手动修改后的配置指纹会改变，应视为该基准的派生设计。

这套基准使用已实现的 Geometry 1.0 接口。任意位置控制点、任意分段配方和 CSV 批量事务导入仍按仓库 docs/GEOMETRY_IMPORT_V2.md 的 2.0 草案推进，尚不能在客户端导入。
