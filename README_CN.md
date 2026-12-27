# Volume Sculpt 1.1.0-rc.2

直接在 [3D Slicer](https://www.slicer.org/) 的三维体渲染上画套索，松开鼠标即可移除圈内结构，或只保留圈内部分。旋转视角可以接着剪。每次操作都作用于独立预览，原始影像保持不变。

[English](README.md) · [更新记录](CHANGELOG.md) · [MIT 许可](LICENSE.txt) · 贡献者 **mfl1227**

![直接在头部 CT 体渲染上画阶梯形套索，右图旋转后可见不同深度的切面](Docs/HeadSteps.png)

### 在头部体渲染上剪出不规则切面

左图的黄色轨迹和青色闭合边围成要移除的区域。右图是同一份预览剪切后旋转相机的效果。下面两例在同一头部 CT 上分别画出偏侧缺口和起伏曲线。

| 偏侧弧形缺口 | 波浪形切面 |
|---|---|
| [![偏侧打开的三维缺口](Docs/HeadNotch.png)](Docs/HeadNotch.png) | [![起伏曲线形成的切面](Docs/HeadWave.png)](Docs/HeadWave.png) |

头部图使用 Slicer 公开样例 [CT-MR Brain 的 CTBrain](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/6a5b6caccb76576a863beb095e3bfb910c50ca78f4c9bf043aa42f976cfa53d1) 实机拍摄。展示副本保留强度大于 −350 的最大连通区域，在切片内平滑，将层间距从 2.528 毫米线性插值到约 0.506 毫米，并用自定义颜色和不透明度区分骨与软组织。插值不增加原始扫描细节。预处理与相机旋转属于演示设置，实际裁剪由插件完成。

### 移除部分肋骨

![左图在体渲染上画出套索，右图旋转三维视角展示切面深度](Docs/Remove.png)

## 用 CTChest 体验裁剪

1. 在 **Sample Data** 中下载 **CTChest**。从 **Segmentation** 打开 **Volume Sculpt**，选择体数据并点击 **Initialize preview**。
2. 选择 **Remove inside**，在第一个可见三维视图中按住 **S**，用鼠标左键沿肋骨拖动。黄色是已画出的路径，青色直线是当前闭合边。
3. 松开左键即可移除圈内区域。**套索沿当前视线贯穿体数据**，被遮挡的结构也会受影响。松开 S 再拖动左键，旋转检查背面。可用 **Undo** 和 **Redo** 比较效果。
4. 点击 **Reset mask**，换成 **Keep inside**，尝试只保留套索内部。**Reset rendering** 仅重置渲染效果，已剪过的区域保持不变。

![只保留套索内部的体渲染预览](Docs/Direct.png)

## 安装候选版

先保存场景，停用已有副本。将源码解压到固定目录，在 **Settings → Modules → Additional module paths** 中添加含 VolumeSculpt.py、VolumeSculptLib 和 Resources 的内层 **VolumeSculpt** 文件夹，重启 Slicer。卸载时移除该路径并重启。插件使用 Slicer 自带的 Volume Rendering 和 Segmentations，无需另装扩展或 Python 包。

截图来自 macOS 上的 Slicer 5.12.4，修订号 34645，应用架构 amd64。其他平台和 Preview 版本尚未验证。

## 检查预览，按需导出

| 在体渲染上画套索 | 松开鼠标后的体渲染 |
|---|---|
| [![圈选中](Docs/Lasso.png)](Docs/Lasso.png) | [![保留圈内结果](Docs/Keep.png)](Docs/Keep.png) |

上方示例在 **Advanced** 中开启 **Density threshold**，使用 CTChest 的 208–1600 区间。请根据自己的体数据调整。普通模式下，整体不透明度调节范围为原值的 0–2 倍。阈值模式下使用 0–1 的绝对不透明度，并禁用 Shift。

点击 **Create Segment** 前请核对 **Export**。关闭过滤时导出整个保留掩膜。开启过滤后，普通模式根据标量不透明度筛选，默认下限为 0.020，不计算梯度不透明度及射线合成。阈值模式取掩膜与源数据强度区间的交集，包含两端。只有正确校准的 CT 才能将该数值解释为 HU。

![可选步骤，将保留结果导出为可编辑的 Segment](Docs/Segment.png)

在 **Segment Editor** 中复核、编辑和保存。切换、修改或重建源数据前请先导出，否则可能丢失未导出的掩膜和撤销历史。

## 限制和样例来源

绘制中若视图尺寸改变，请重画当前笔。切到纯切片布局后，回到三维布局并重新开启 Sculpt mode。不支持非线性父变换。满量程 8 位和 16 位输入会增加预览内存需求。无法安全隐藏体素时，插件会拒绝初始化。备用 VTK 叠加绘制可能比 Qt 慢。

胸部展示图取自 [SlicerTestingData](https://github.com/Slicer/SlicerTestingData) 公开样例 [CTChest](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/4507b664690840abb6cb9af2d919377ffc4ef75b167cb6fd0f747befdb12e38e) 的 Slicer 实机画面。两种模式分别演示。两张胸部对照图的右侧均在松手后将相机水平旋转 20°、上仰 6°，展示剪切深度。下方两张完整界面截图保留相同视角，便于核对套索和切口。导出图中的分割设为青绿色。另用公开样例 [CTACardio](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/3b0d4eb1a7d8ebb0c5a89cc0504640f76a030b4e869e33ff34c564c3d3b88ad2) 验证了操作。仓库不含原始影像。

本工具用于科研和教学，尚未针对临床决策进行验证。
