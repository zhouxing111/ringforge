# RingForge 桌面视觉约定

界面采用 Material Design 3 的颜色角色与组件层级，按 Windows 桌面科学软件的密度实现。主窗口、导航、弹窗和图形画布均为白底；浅蓝只用于选中态和次要操作。系统深色模式不会改变软件的白色主题。

| 角色 | 取值 | 用途 |
| --- | --- | --- |
| Surface | `#FFFFFF` | 页面、卡片、表格、绘图底色 |
| Surface low | `#F8FAFD` | 项目摘要、只读输入和日志 |
| Primary | `#1558D6` | 保存、开始运行、确认入队、焦点 |
| Primary container | `#E8F0FE` | 导航选中、表格选中、L25 入口 |
| On surface | `#202124` | 正文和标题 |
| On surface variant | `#5F6368` | 说明、标签和单位 |
| Outline variant | `#DFE3E7` | 卡片、表格与分隔线 |

颜色在 `src/ringforge/desktop/theme.py` 中定义，样式由 `assets/style.qss` 读取角色名称生成。新增页面复用 `widgets.py` 的 card、button、field_row，避免页面各自定义颜色。保存和执行用 filled 主按钮，普通操作用 outlined 按钮，较低优先级操作用 text 按钮。中断工作进程使用单独的红色文字按钮。

导航使用图标与中文名称；选中项是浅蓝圆角容器，键盘仍支持 Ctrl+1…5。卡片圆角 16 px，输入框 8 px，按钮为胶囊形；间距以 4/8 px 为基础。主页面最小尺寸 1280×800，不提供手机布局。长表格保留横向滚动，长参数表保留垂直滚动。

图标为仓库内的 SVG，不依赖网络或外部图标字体。Windows 优先 Segoe UI，缺失字形由中文字体回退。Qt 调色板显式设置明亮主题、禁用态和选择颜色；键盘焦点、选中态、禁用态分别保留。绘图仍使用同一套 Python 渲染函数，图形颜色与界面协调，数据和计算不随主题改变。

参考：[Material Design 3 · Color roles](https://m3.material.io/styles/color/the-color-system/)、[Toolbars](https://m3.material.io/components/toolbars/guidelines)。本项目是 PySide6 原生控件的风格适配，并非官方 Material 组件实现。
