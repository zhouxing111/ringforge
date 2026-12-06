# 几何与批量导入协议 · 2.0-draft.1

状态：**2.0 批量协议设计草案**。v0.2.0 已在 Geometry 1.0 下实现圆 / 椭圆 / 跑道、等宽 / 固定正弦分段变宽及六组 C 波段基准，见 [基准库](../src/ringforge/guide/benchmarks.md)。本文件定义的任意控制点、任意分段、姿态、独立上下总线和 CSV 事务导入尚未实现；示例不会自动升级项目或启动求解器。附带脚本只检查草案格式与引用关系。

## 1. 本次需求对应的结构调整

当前软件已分离中心线形状与固定线宽模式。下一轮扩展到任意位置控制点和分段配方：

```text
中心线：circle / ellipse / racetrack
                    ×
线宽：uniform / control_points / segments
                    ↓
法向偏置生成边界 → 放置总线 → 校验 → 绘图 / FDTD / 后续 GDS
```

三种中心线均可采用三种线宽模式。“变宽微环”不再是与圆、椭圆并列的形状。

| 中心线 | 设计输入 | 明确的含义 |
| --- | --- | --- |
| circle | radius_um | 中心线半径 |
| ellipse | a_um, b_um | 长、短半轴，a≥b，长轴沿局部 x |
| racetrack | bend_radius_um, straight_length_um | 两个圆弧弯道的半径；**每一条**直段的长度 |

跑道形外形由上下两条水平直段和左右两个半圆组成。直段总长为 2L，周长为 2L+2πR。L=0 允许表示圆形退化结构，但引用直段的分段配方会被拒绝。弯道初版为 circular；Euler 弯道需要独立类型，不能静默替换。

pose 可指定整体平移与旋转，应用于环、总线和端口。所有形状参数仍表示局部中心线；默认围绕中心线对称变宽。固定内边缘或外边缘会改变真实中心线，需要后续显式建模，不混入本次默认语义。

## 2. 如何指定“不同位置”

统一使用 **u=s/P**：s 为沿中心线的弧长，P 为周长。位置从局部上方中点开始，沿逆时针前进，0≤u<1。

| u | 圆、椭圆、标准跑道形中的位置 |
| --- | --- |
| 0 | 上方中点 |
| 0.25 | 最左侧中点 |
| 0.50 | 下方中点 |
| 0.75 | 最右侧中点 |

u 不是椭圆参数角，也不是笛卡尔极角。椭圆需要弧长积分及反解，跑道形需要直段和圆弧的分段弧长映射；不能用 θ/(2π) 假装弧长。环闭合处 1 与 0 是同一位置，控制点中只保存 0，不重复输入 1。

跑道形另外提供具名段，其局部 t 也沿逆时针增大：

| 段名 | t=0 → t=1 |
| --- | --- |
| top_straight | 右上直弯接点 → 左上直弯接点，跨过全局 u=0 |
| left_bend | 左上接点 → 左下接点 |
| bottom_straight | 左下接点 → 右下接点 |
| right_bend | 右下接点 → 右上接点 |

具名段只用于跑道形。圆、椭圆使用全局 u 区间；自定义区间可命名为 coupling_upper、left_widening 等，但名称本身不改变坐标。

## 3. 三种线宽输入

### A. 等宽

```json
{"mode": "uniform", "width_nm": 450}
```

### B. 任意位置控制点

```json
{
  "mode": "control_points",
  "coordinate": "normalized_arclength",
  "interpolation": "periodic_smoothstep",
  "points": [
    {"u": 0.00, "width_nm": 450},
    {"u": 0.04, "width_nm": 450},
    {"u": 0.25, "width_nm": 650},
    {"u": 0.46, "width_nm": 450},
    {"u": 0.54, "width_nm": 450},
    {"u": 0.75, "width_nm": 700},
    {"u": 0.96, "width_nm": 450}
  ]
}
```

这个配方在上下耦合区保留 450 nm，左右弯曲区分别增宽到 650 和 700 nm，支持非对称设计。点必须严格按 u 递增，第一点必须是 0，不允许重复点。

初版插值定义为：相邻点之间令 t 由 0 变化到 1，w=w₀+(w₁−w₀)(3t²−2t³)。最后一点与首点跨越闭合处同样插值。这样在各控制点处斜率为零、闭合处一阶连续，且不会超出相邻端点线宽。相邻点等宽时形成平台。

这是一个明确、稳定的初版插值策略，不等于任意斜率样条。后续需要指定斜率或更高阶光滑性时应添加新的 interpolation 枚举和相应校验，不能改变已有配方含义。

### C. 分段宽度与平滑过渡

```json
{
  "mode": "segments",
  "base_width_nm": 450,
  "segments": [
    {
      "name": "left_widening",
      "span": {"coordinate": "segment", "segment": "left_bend", "start_t": 0, "stop_t": 1},
      "width_nm": 650,
      "transition_in_um": 2,
      "transition_out_um": 2
    },
    {
      "name": "right_widening",
      "span": {"coordinate": "segment", "segment": "right_bend", "start_t": 0, "stop_t": 1},
      "width_nm": 700,
      "transition_in_um": 2,
      "transition_out_um": 2
    }
  ]
}
```

该配方在左右弯道内变宽，直段保持 450 nm。过渡长度使用真实微米，不按采样点数定义。进入和离开过渡均位于 span **内部**，两段过渡之间为目标宽度平台；过渡长度之和不得超过区间弧长。过渡采用同一 smoothstep，端点回到 base_width_nm。

全局区间格式为 `{"coordinate":"normalized_arclength","start_u":0.90,"stop_u":0.10,"wrap":true}`。跨闭合点必须显式写 wrap=true；相同首尾不表示整环，应使用 uniform。区间默认不允许重叠，包含过渡范围；不采用不透明的“后面覆盖前面”规则。

**跑道形的额外检查**：直线与圆弧接点曲率发生跳变。如果线宽恰在接点处变化，偏置后的内外边界可能出现切向折角。实现时需检测边界切向连续性，要求接点处宽度斜率为零，或让过渡避开接点。不能仅凭中心线连续就声称边界平滑。

## 4. 总线、耦合间隙和制造偏差

上、下总线独立设置 width_nm、gap_at_anchor_nm、extension_um。add_drop 需要两条总线；all_pass 只需要下总线。

默认上总线参考 u=0，下总线参考 u=0.5，沿该处中心线切向布置。gap_at_anchor_nm 表示**名义设计在参考位置的边到边间隙**。几何输出还应另报实际全局最小间隙及其位置，两者不能混为一谈。

- 环上某处变宽后，如果它比预期耦合区更接近总线，应在预览中标出并报错或提示；不能悄悄移动总线来掩盖问题。
- 耦合区环宽从唯一的 width_profile 读取，不再另存一份可能冲突的 ring_coupling_width。客户端的“锁定耦合区线宽”应生成相应平台和约束。
- 制造扰动时锁定**名义中心线与总线位置**，只对制造轮廓应用偏差。不能重新摆放总线、把实际间隙又恢复成名义值。
- 统一 CD 定义为总线宽偏差，不是每侧边缘偏移。对环和总线同时施加相同 CD 时，在上下参考位置有 g_actual=g_nominal−CD+extra_gap_bias。一般位置仍以实际多边形距离为准。
- 跑道形的平行直段长度由 straight_length_um 决定。两条直总线不另提供一个可以任意修改的“有效耦合长度”；真正改变交互长度需要改变总线路径或环的直段。

线宽参考面固定为顶硅上表面的掩模轮廓。非垂直侧壁需要计算沿高度变化的宽度和间隙，不能只看俯视图。当前求解器适配器仍仅支持已确认的 90° 侧壁。

## 5. 推荐的批量输入包

常规批量设计用 **CSV 设计表 + JSON 配方文件**。复杂配方不塞进一个 Excel 单元格；CSV 只引用配方 ID。软件内部统一编译成完整、可独立复现的设计 JSON。

```text
my_batch/
  manifest.json
  designs.csv
  variations.csv
  profiles/
    process_soi220.json
    simulation_preview.json
  widths/
    uniform450.json
    asymmetric_points.json
    racetrack_segments.json
```

所有引用均为包内相对路径，不包含某台电脑的 C:\ 安装路径。将来可将同一目录打包为 .rfbatch.zip；ZIP 解包、大小限制与路径检查需要在正式导入器中实现，当前校验脚本只接受目录。

manifest 声明 schema_version、批次 ID、设计表路径、工艺 / 仿真 / 线宽配方字典、默认配方、离散精度和导入策略。配方 ID 必须与其文件内部 profile_id 对应，导入时解析并冻结实际内容。离散精度放在 defaults.geometry_sampling 中，不散落为不同入口的隐式常数。

### 设计表字段

| 字段 | 规则 |
| --- | --- |
| design_id | 必填且本批唯一；建议 C001 / E001 / R001，按文本处理 |
| centerline_type | circle / ellipse / racetrack |
| radius_um | 仅圆形使用 |
| a_um, b_um | 仅椭圆使用，a≥b>0 |
| bend_radius_um, straight_length_um | 仅跑道形使用 |
| ring_width_nm | 等宽模式的快捷输入 |
| width_profile_id | 复杂线宽配方引用；与 ring_width_nm 二选一 |
| upper_bus_width_nm, upper_gap_at_anchor_nm | 上总线；add_drop 必填 |
| lower_bus_width_nm, lower_gap_at_anchor_nm | 下总线必填 |
| bus_extension_um | 示例中两总线共用；完整 JSON 可分别设置 |
| process_profile_id, simulation_profile_id | 可留空继承 manifest 默认值 |
| topology | add_drop / all_pass，缺省 add_drop |
| label, tags, notes | 可选；tags 以分号分隔 |

无关形状的参数列应留空，不能填 0 充数；未知列、重复列名和不能解析的数值均应报错。数值不附带 nm/µm 字符，列名已固定单位；小数点使用英文点，可接受科学计数法。文件为 UTF-8 CSV，可带 BOM。

示例：

```csv
design_id,centerline_type,radius_um,a_um,b_um,bend_radius_um,straight_length_um,ring_width_nm,width_profile_id,upper_bus_width_nm,upper_gap_at_anchor_nm,lower_bus_width_nm,lower_gap_at_anchor_nm,bus_extension_um
C001,circle,8,,,,,450,,450,180,450,180,3
E001,ellipse,,10,8,,,,WP_ASYM,450,180,450,200,3
R001,racetrack,,,,8,6,,WP_RACE,450,180,450,200,3
```

同一形状可复用配方，不代表必然满足耦合区、弯曲或加工约束，仍需逐个编译和几何校验。

## 6. 工艺与仿真数据如何一起导入

工艺配置不应在几百行设计表中重复抄写。process_profile 包含已有 process 和 optical 字段；simulation_profile 包含运行设置与 purpose。示例 purpose=geometry_preview，不分配求解许可证。

variations.csv 单独保存 corner_id、cd_bias_nm、etch_bias_nm、silicon_bias_nm、extra_gap_bias_nm。每包有且仅有一个全零 nominal 工况。设计表与工况表按笛卡尔积展开，6 个设计×7 个工况得到 42 个待验证案例，而不是 42 个已经运行的结果。

示例扰动数值仅用于演示，不代表 SITRI 的已知公差。实际 Si、刻蚀、Slab、最小线宽与间隙均需在每个工况下重新检查。随机工况还必须记录分布、参数相关性、采样方法与 seed，初版不在 CSV 中隐式随机展开。

## 7. 导入与执行分开

原生客户端新增「导入几何设计」，与当前「导入光谱 CSV」分开。建议流程：

```text
选择输入包 → 检查版本、字段、引用与单位
           → 编译完整设计 → 逐设计 / 逐工况检查几何
           → 显示设计表、结构预览、线宽曲线与错误定位
           → 用户提交导入 → 原子归档
           → 另行创建和确认 FDTD 任务
```

预览不覆盖当前打开的单个设计。确认导入前不修改设计数据库；失败时不留下半批“成功导入”的记录。初版 on_error=abort，整批中止。后续若允许在预览中勾选合法子集，应形成新的显式批次并保留失败清单，禁止静默跳过。

导入表应包含：原始行号、Design ID、中心线类型、线宽模式、最小/最大宽度、周长、最小曲率半径、名义与最小实际间隙、几何状态、求解准备状态。点击任意行同时展示俯视图和 w(s)/w(u) 曲线，联动标记选中位置与耦合区。

批量任务后续独立设置串行 / 并行数、许可证与内存预算、失败重试次数。默认串行；导入绝不自动执行 FDTD。模板、材料、模式和收敛条件未确认时，设计可归档但任务不能标记为 solver_ready。

## 8. 必需的质量与追溯信息

校验分层：

| 层次 | 必须检查 |
| --- | --- |
| 文件与协议 | 版本、编码、单位、非有限数、未知列、缺失引用、重复 ID |
| 线宽函数 | 正宽度、控制点顺序、周期闭合、区间重叠、过渡长度与接点连续性 |
| 连续几何与离散轮廓 | 自交、孔洞、环总线碰撞、全局最小间隙及位置、内外边界切向 |
| 数值离散 | 内外边界弦误差、线宽误差、最大步长与点数上限，弯直接点和配方节点必须采样 |
| 工艺与求解 | 真实工艺规则、参考面与侧壁、模式支持、归一化、网格和时间收敛 |

采样不再只输入一个固定 N。建议指定 max_chord_error_nm、max_width_error_nm、max_step_um 和 max_points，自适应细分内外边界；默认数值只属于离散精度，不能冒充代工厂规则。宽度斜率和曲率可作为诊断量，几何光滑本身不能证明传播绝热或单模。

身份与去重分开：

- design_id 是人工可读名称；几何、名义工艺的规范化内容形成 design_hash，不包括标签和备注。
- 编译后的轮廓另存 artifact_hash 与 geometry_engine_version，便于识别代码或采样改变。
- job_hash 还包含光学设置、制造工况、仿真配置、模板哈希、后端和实际求解器版本。
- 每次运行尝试有独立 run_id。相同 design_id 的不同内容默认报冲突，可显式创建新修订；不覆盖历史结果。
- 保存源文件哈希、批次 ID、原始行号、原始输入、全部展开参数和软件 / 协议版本。后续修改共享配方不能改变已经归档的设计。

求解运行状态和 QC 状态分开记录。求解器结束、结果归档、数值验证通过是不同事件；只有满足结果完整性和相应 QC 的数据才进入后续训练集。

## 9. 编程入口与统一输出

表格导入只是一个入口。人工界面、CSV 批次和后续 AI / Python 调用都应先产生完整 DesignSpecV2；解析、缺省值展开、配方解析后再交给同一个几何生成函数。目标接口为 `build_geometry(design: DesignSpecV2) -> GeometryArtifactV2`，目前尚未实现。

单个完整 JSON 示例见 examples/design_batch_v2/resolved_racetrack.json。程序生成单个设计时可直接构造同一格式，不必绕成 CSV。大量程序输出后续可用 JSONL（每行一个完整设计）；草案校验器当前只读取 manifest 指向的 CSV，不宣称已支持 JSONL 导入。

GeometryArtifactV2 应包含：统一米制中心线 / 内外边界 / 总线多边形、逐点 u 与真实弧长 s、切向和外法向、实际宽度、中心线曲率、具名段标签、端口参考位置与方向、最小间隙位置、离散误差估计及来源指纹。线宽控制点和过渡端点应作为强制采样位置，不能因分辨率变化而丢失。

FDTD 适配层消费同一份轮廓，再根据工艺和模板生成高度、材料、区域、源与监视器；更改形状后必须同步更新这些位置。端口参考位置不是可以不加检查地直接当作 PML 内的光源位置。

后续 GDS 也应消费同源轮廓，并另记图层映射、数据库单位和网格吸附误差；吸附后的版图应再次检查，不能静默声称它与吸附前仿真轮廓完全相同。

## 10. 版本迁移与本次交付

版本 1 的 radius_um、axis_ratio、delta_width_nm、shape_factor 不能直接当成版本 2 的新字段使用。旧椭圆宽度按参数角定义，新协议按弧长定义，相同数字不保证同一轮廓。旧项目继续按旧引擎读取；显式迁移应保留原文件、引擎版本及转换误差，再与旧轮廓作误差对照。

本次提供：

- `docs/schemas/geometry-import-v2.schema.json`：机器可读草案。
- `examples/design_batch_v2/`：三类几何的等宽 / 变宽示例、工艺配方和七种示例工况。
- `scripts/validate_design_batch_v2.py`：协议与引用校验，报告 geometry_status=not_evaluated、simulation_submitted=false。

```bash
python scripts/validate_design_batch_v2.py examples/design_batch_v2
```

这些是下一轮实现的可检查契约，不是已接入当前客户端的导入按钮。实现顺序建议：中心线和线宽新模型 → 三类几何与边界校验 → 客户端线宽编辑和联动图 → 批次预检与事务导入 → FDTD 任务展开和调度。
