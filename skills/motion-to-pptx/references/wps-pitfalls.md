# WPS 动画实测坑

以下均为在本机 WPS 上实测得到的行为，PowerPoint 不一定相同。交付目标为 `wps`
时按本文件处理；为 `pptx` 时需另行验证。

## 1. wipe 方向相反

XML 里 `filter="wipe(right)"` 在 PowerPoint 是"从左往右"，在 WPS 是从右往左。
以 WPS 为交付目标时翻转方向：想要左→右，写 `direction: "left"`。

## 2. 多段 motion path 不叠加

同一对象连续两段 `path_*`（如先右后下）时，第二段从对象原始位置重新开始，而不是
从第一段终点继续。要斜着飞就用单段 `path_diagonal_down_right` /
`path_diagonal_up_right`，不要链式拼接。

## 3. 预设路径只有画布 25%

`path_down/up/left/right` 的位移是画布宽或高的 25%，对角线是 25%×25%。
需要精确沿连线（例如服务→节点的 -174,+48）时，导出后改 XML：

```xml
<p:animMotion path="M 0 0 L dx dy E" pathEditMode="relative">
```

dx = Δx / 画布宽，dy = Δy / 画布高。WPS 能正确渲染。每次重新导出后都要重跑这段
后处理。

## 4. 触发器的计时基准

- `with-previous` 的 `delay` 从**该点的那一次单击**算起，不是从上一效果结束算起；
- WPS 里单击不会推进正在播放的动画，只会触发下一个 click 组或翻页；
- 因此"一拍一击、拍内 with-previous + 小延迟"是最稳的模型。

## 5. 截图会扰动放映

对放映窗口调用 `PrintWindow` 时，有时会顺带把点击序列推进一拍（空转时最明显），
导致截图与预期拍点错位。可靠做法：

- 用 `SlideShowWindows.Item(1).View.Next()` 定拍；
- 等动画跑完再截图；
- 截完比对帧内容，发现错位就重开放映。

`Next()` 是"下一拍"，不是"下一张"；播完最后一拍才翻页。

## 6. 其他

- `SlideShowSettings.StartingSlide` 与 `Slide.Select()` 不生效，放映总是从第 1 页开始；
- 导出/覆盖 pptx 前先结束残留的 `wpp` 进程，否则报 `WinError 32`；
- `PrintWindow` 只能截到窗口矩形，需按窗口尺寸建位图（窗口含黑边时会被裁）。

## 7. 截图必须按窗口真实像素建位图

PowerShell 进程默认不是 DPI-aware，`GetWindowRect` 返回的是被系统虚拟化过的坐标，
而 `PrintWindow` 按物理像素绘制。两者混用时，固定 1920×1080 的位图会把窗口内容
拉伸/裁切，**幻灯片底部的字幕正好被切掉**。

`verify_play.ps1` 的处理：

- 启动时调用 `SetProcessDPIAware()`；
- 位图尺寸取 `GetWindowRect` 得到的真实宽高（`-Width/-Height` 只用于强制指定）；
- 放映窗口先 `ShowWindow(..., SW_MAXIMIZE)`。

如果自己写脚本，别硬编码 1920×1080。

## 8. 放映工具条会盖住底部字幕

窗口化放映时，WPS 会在窗口底部浮出一条工具条（约 100px 高，出现在左下）。
逐拍字幕通常就落在这一带，截图上会表现为"字幕时有时无"。

这不是动画错误。处理方式：

- 等工具条自动隐藏：`verify_play.ps1` 的 `SettleMs` 默认 3000；
- 复核字幕位置用 `Slide.Export(<file>, "PNG", 1280, 720)`，它导出的是完整静态页；
- 真机验收以全屏放映为准。

## 9. 长时间放映会自己死掉

实测：全片 30 拍采到第 15 拍时，`PrintWindow` 抛
`RPC 服务器不可用 (0x800706BA)`，放映进程退出。这是 WPS 侧的问题，不是 deck 的
动画错误；同一份 pptx 分页重采都能跑完。

处理：

- `verify_play.ps1` 现在**每完成一拍就落盘 `samples.json`**，崩溃时已采的帧和
  毫秒数不会丢；
- 分页采：`-FromSlide N -ToSlide N` 各跑一次，再对每段跑 `analyze_play.py`，
  用 `--merge` 把报告串起来（最终报告的 `scope.slides` 必须覆盖全部页面）；
- 崩溃后先结束残留的 `wpp.exe`（`taskkill /F /IM wpp.exe`），再重开；
- 不要用"多按几次 Next"来追赶错过的拍：动画进行中的点击会被吞掉。

