# SCRIPT_FRAMEWORK

游戏/任务无关的 **图像自动化平台**（Windows）。由 `AnimalParty_Script`（2024–2026 控制台版）
重构而来：保留已验证的 OpenCV 模板匹配 + event DSL 引擎，升级为 PySide6 桌面应用。

## 启动

```bash
pip install -r requirements.txt   # 国内加速可加 -i https://pypi.tuna.tsinghua.edu.cn/simple
python app.py
```

热键（全局，任何窗口焦点下可用）：**F8 启动/暂停** · **F12 停止**（不退出应用）
文件启动信号：监听仓库根 `obj/.start_signal`（与旧 Timer / new_main 共用）；出现则自动启动当前项目（已在跑则忽略）。
关闭窗口 = 最小化到托盘，脚本与定时任务继续跑；托盘右键 → 退出 才真正退出。

## 功能地图

| 页面 | 功能 |
|---|---|
| 运行控制 | 启动/暂停、main 脚本切换、当前事件/行/点击计数、实时彩色日志、防挂机点击 |
| 脚本编辑 | event DSL 高亮编辑、图片名/原子操作补全、语法与缺失素材检查、插入图片行、右键预览素材 |
| 素材管理 | 缩略图网格 + **被引用次数**、未引用/缺失筛选、引用位置跳转、替换（旧图备份）、**截图裁剪取图**、屏幕匹配测试 |
| 定时任务 | 每日/单次/间隔循环触发；动作序列可视化编排：**执行 bat/命令**、启动/停止脚本、置顶窗口、锁屏/解锁、等待；模板一键导入；执行历史 |
| 箱子识别 | 按日期识别奖励截图（PaddleOCR + 模板匹配，二选一或自动降级）、每日汇总表、趋势柱状图、失败人工复核、CSV 导出 |
| 设置 | 全局（托盘/热键/日志目录）+ 项目（阈值/延迟/Steam/区服/锁屏密码）+ 新建项目 |

## 多项目架构

```
projects/<项目id>/
├── project.json    # 项目配置（引擎通用键 + env 私有键）
├── event/          # DSL 脚本
├── target_image/   # 素材图
└── scripts/        # 该项目的 bat/命令（定时任务 shell 动作调用）
```

新建项目 = 设置页一键创建骨架，左侧栏切换。`core/` 引擎不含任何游戏特定代码。

## event DSL（与旧版完全兼容）

```
# 注释
$原子操作              $sleep-1.5  $l_p-100,200  $scroll-&1(负数用&)  $write-文本  $k_p-f  $k_r-f
<键>-<素材路径>        Left-target_image/start.png          匹配后点击/按键
<键>-<素材路径>-<秒>   Left-target_image/prize_open_all.png-20   超时跳过
{事件名}-<素材路径>     {start}-target_image/optional_room.png    匹配后执行 event/事件名.txt
```

相对旧版的修复：单行异常不再中断整晚挂机（记日志跳过）；`$k_r` 真正释放按键；
`$write-带-横杠-文本` 不再崩溃；缺失素材行跳过并在 UI 检查面板标红。
main 脚本每轮循环重读，编辑保存后下一轮自动生效。

## 定时动作库（scheduler/actions.py）

`@register` 装饰器注册新动作，UI 参数表单自动生成，零界面代码。

内置：`shell`（bat/命令）、`restart_game` / `launch_game`（Python 启停 Steam 游戏，**推荐**，避免 bat+`start` 挂死）、
`start_script`、`stop_script`、`focus_window`、`lock_desktop`/`unlock_desktop`（配 AHK 假锁屏；
**未设置密码时自动跳过**）、`wait_until`、`wait_sec`、`click_until`（超时内循环点图，如 retry）。

旧 `Timer.py`/`TimerNoon.py` 的过夜流程 = 内置模板（解锁 → **restart_game** → 等待 →
置顶 → click_until retry → 启动脚本 → 2:30 锁屏）。另有「仅启动脚本」模板方便测 F8。

## 从旧版迁移说明

- `event/`、`target_image/` 已复制到 `projects/party_animals/`，与旧版互不影响
- 原硬编码项（Steam 路径、区服、匹配阈值 0.006 等）在 设置页/`project.json` 修改
- 锁屏密码在项目 env 中配置（设置页掩码输入）
- 箱子识别默认读取旧日志目录 `../log`，可在页面/设置中改

## 开发

- `python tests/smoke_gui.py` — 离屏 GUI 冒烟测试
- `python core/__main__test.py` — 引擎无头测试（引用统计/脚本检查）
- 日志：`log/YYYY.MM.DD.txt`，截图：`log/YYYY.MM.DD_PicLogger/`，素材删除备份：`log/.trash/`
