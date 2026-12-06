# 几何批量输入示例（设计草案）

协议 `2.0-draft.1`，尚未接入 v0.2.0 客户端。已实现的六组 C 波段等周长基准及导出接口见 [基准库说明](../../src/ringforge/guide/benchmarks.md)，使用 Geometry 1.0。当前「导入光谱 CSV」只用于光谱，请勿将本目录的设计表当作光谱导入。

- C001 / C002：圆形，分别为等宽和非对称位置控制点。
- E001 / E002：椭圆，分别为等宽和同一控制点配方。
- R001 / R002：跑道形，分别为等宽和左右弯道独立变宽。
- 示例中上下间隙可独立设置。
- 七个工况展开为 42 个待验证案例；不运行仿真。
- 工艺和扰动数值仅为示例，未知字段保留 null，不代表已确认的工艺容差。

```bash
python scripts/validate_design_batch_v2.py examples/design_batch_v2
```

脚本检查格式、引用、配方基本规则和工况截面关系。**不生成版本 2 轮廓，不检查实际自交 / 间隙，不写设计数据库，不分配 FDTD 许可证。** 完整规范见 `docs/GEOMETRY_IMPORT_V2.md`。

设计表可直接用文本或表格软件编辑。复杂线宽放在 widths/ 下，保持 JSON 配方与 CSV 中的 ID 一致。缺省工艺和仿真配方由 manifest 引用；源文件都位于同一目录内，可整体复制。

`resolved_racetrack.json` 展示解析配方和缺省值之后的完整单设计格式，可作为后续 Python / AI 生成器的目标输入。离散精度统一在 manifest 的 defaults.geometry_sampling 中设置。
