# 迁移到 macOS 指南

> 原项目运行于 Windows（计划任务 + 黑框隐藏 + baostock/akshare 数据源）。
> 本指南记录在 macOS（Apple Silicon）上完整运行所需的全部适配点与操作步骤。

## 一、环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| Python | **≥3.10（推荐 3.12）** | requirements 中 vectorbt/quantstats 需 py3.10+；本机用 `/opt/miniconda3/bin/python3.12`（如无 conda，可用 Homebrew `python@3.12`） |
| 数据 | 仓库内 `data/cache/` 已有完整库（bars.db 1.5G 等） | 从 Windows 拷贝即可，读取走 `data/cache.py` 自动合并 |
| 分钟数据 | 可选 | 未提供时 `convert_7z_to_parquet.py` 安全退出（"目录不存在"），日线链路不受影响 |

## 二、安装依赖（一次性）

```bash
cd <项目目录>  # 例如 ~/Documents/dph
/opt/miniconda3/bin/python3.12 -m venv .venv        # 若无 conda：python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt scipy fonttools requests py7zr pillow
.venv/bin/pip install "pandas>=2.2,<3"              # ★必须：pandas 3.x 与项目代码不兼容
.venv/bin/pip uninstall -y vectorbt                  # ★vectorbt 1.x 要求 pandas>=3，与项目冲突；项目未引用它
```

> **★ pandas 版本铁律**：项目代码按 pandas 2.x 编写。pandas 3.0 行为变更已实测导致
> `/api/live/ranks` 等接口 500（pivot 重复索引报错）。**必须安装 pandas 2.2.x（或 <3）**，
> 且不要用 conda base 的 pandas 3.0.5 直接跑项目脚本。
> vectorbt 1.x 要求 pandas>=3.0.3 → 与项目冲突，卸载（可选依赖，项目未 import）。

## 二·补、macOS 迁移踩坑记录（2026-08-19 实测）

| # | 坑 | 根因 | 处理 |
|---|---|---|---|
| 1 | `ctypes.windll` 黑框隐藏报错 | Windows 独有 | 全项目已有 try/except，macOS 自动跳过（未改） |
| 2 | `schtasks` 计划任务查询 | Windows 独有 | `dev_auto.py`/`health_check.py`/`health_scan.py`/`deck/system_live.py` 改平台分支（launchctl） |
| 3 | launchctl bootstrap 报 I/O error 5 | plist 的 `<array>` 未闭合（模板函数 bug） | 修复 `install_launchd.sh` 模板；`plutil -lint` 宽松不报但 launchd 严格解析拒绝 |
| 4 | `launchctl list` 查不到 gui 域任务 | 非 GUI 会话下无参 list 只看当前域 | 改显式 `launchctl print gui/<uid>` 解析 label |
| 5 | pandas 3.0 接口 500 | pandas 3 破坏性变更 | venv 固定 pandas 2.2.x |
| 6 | 全市场增量拉取熔断（连续失败 10 只） | 高 RTT 网络 5000+ 只长跑易中途抖动 | `incremental_daily.py` 熔断阈值 10→30 + 冷却 30s 自愈 |
| 7 | `lsof -ti TCP:8787` 返回错误 PID | 未过滤 LISTEN 连接 | 改 `-tiTCP:8787 -sTCP:LISTEN` |
| 8 | 接口慢（ranks 29s / stock_check 20s / portal_dash 首调 220s） | 原系统即慢接口 + macOS 冷缓存 + 无估值快照（Tushare 未配） | 属预期，有缓存兜底；后续可配 Tushare 生成快照加速 |

## 三、Windows 特有代码适配（已完成，改动清单）

### 1. 计划任务查询/启停（4 个文件，全部改为平台分支）

| 文件 | 原实现（Windows） | macOS 适配 |
|---|---|---|
| `dev_auto.py` | `schtasks /Query//Change`（熔断启停） | 非 win32：恒视为已启用，启停为空操作（launchd 手动管理） |
| `data/health_check.py` | `schtasks /query` | 非 win32：改查 `launchctl list` 的 `com.dshquant.*` |
| `data/health_scan.py` | `schtasks /query /v` | 非 win32：改查 `launchctl list` 的 `com.dshquant.*` |
| `deck/system_live.py` | `schtasks /Query` 下次运行时间 + `netstat -ano` | 非 win32：launchd 加载状态 + `lsof -ti TCP:8787` |

### 2. 黑框隐藏（`ctypes.windll`）

`data/daily_pipeline.py`、`data/incremental_daily_tushare.py`、`data/daily_report_auto.py`、
`data/factor_archive_chain.py`、`factors/opportunities/breakout_monitor.py`、
`deck/ensure_deck.py`、`deck/deck_server.py` 的隐藏黑框代码全部包在
`try/except Exception` 内 → macOS 上自动跳过，无需改动。

### 3. 无需迁移

- `scripts/控制台.py`（Windows 控制台工具，macOS 用 `启动.sh` 代替）
- `启动.cmd` → macOS 对应 `启动.sh`

## 四、每日定时任务（launchd，对应 Windows 计划任务）

一键安装（生成 5 个 plist → `~/Library/LaunchAgents/` 并加载）：

```bash
bash scripts/install_launchd.sh            # 安装/更新
bash scripts/install_launchd.sh --status   # 查看
bash scripts/install_launchd.sh --unload   # 卸载
```

任务对照表（时刻与 Windows 一致）：

| launchd 任务 | 时间 | 脚本 | 对应 Windows |
|---|---|---|---|
| `com.dshquant.afterclose` | 每日 17:35 | `data/after_close_scan.py` | LWQuant-AfterClose |
| `com.dshquant.factorarchive` | 每日 17:40 | `data/factor_archive_chain.py` | LWQuant-FactorArchive |
| `com.dshquant.dailypipeline` | 每日 18:30 | `data/daily_pipeline.py`（每日全链主入口） | LWQuant-DailyPipeline |
| `com.dshquant.devdriver` | 22/02/06/10/14/18 点 | `dev_auto.py --sched` | LWQuant-DevDriver |
| `com.dshquant.deckguard` | 每 30 分钟 | `deck/ensure_deck.py` | LWQuant-DeckGuard |

说明：
- TushareInc（17:30）无需独立任务：`daily_pipeline.py` 的 `run_daily_increment()` 已内部处理
  双通道（Tushare 已配置 → 秒级；未配置 → baostock/akshare 免费源全市场补拉）。
- 周末跳过逻辑在脚本内（`weekday() >= 5`），launchd 到点即触发，脚本自判。
- 日志：`logs/launchd_*.out / .err`。
- 手动立即执行一次（不等时刻）：
  ```bash
  launchctl kickstart gui/$(id -u)/com.dshquant.dailypipeline
  ```

## 五、启动 Web 门户

```bash
bash 启动.sh          # 或 .venv/bin/python launcher.py
```

- 量化门户：http://127.0.0.1:8787
- DeepSeek HARNESS：http://127.0.0.1:3080（若 Node.js 可用且未被占用）
- 数据目录：`LWQUANT_CACHE_DIR` 环境变量 > 仓库 `data/`（launcher 自动设置）

## 六、数据更新链路（每日自动）

```
17:30(并入18:30) Tushare/免费源日线增量 → 17:35 盘后机会扫描 → 17:40 因子档案
→ 18:30 daily_pipeline.py 全链（分钟7z→日线增量→指数→红绿灯→因子池→机会扫描→Pitch→
   三层池→每日信号→组合风控→远期池→突破监控→管道验证）
→ 22/02/06/10/14/18 dev_auto.py --sched（每4h 兜底 + 管道健康探针 + 熔断保护）
```

- 数据源配置：`config/params.yaml` → `data.sources.daily_primary/backup`（baostock 主 / akshare 备）
- 若配置了 `tushare_token`/`tushare_api_url`（非占位符）→ 优先 Tushare 秒级全市场

## 七、已知限制（macOS 迁移后）

1. **分钟数据**：`data/minute/` 未提供 → 分钟类信号（竞价强度等）不更新；日线全域链路正常。
   后续接入：把 7z 放入 `data/minute/download/` 即可（`convert_7z_to_parquet.py` 自动解析）。
2. **外包因子池**：`data/factorpool/` 不存在 → 因子池评分补跑自动跳过（管道有容错），
   机会扫描用旧评分或本地信号。
3. **计划任务倒计时**：Deck 页面"下次运行时间"在 macOS 显示 launchd 加载状态而非具体时刻。
4. **vectorbt/quantstats**：需 py3.10+，Python 3.9 venv 不可装；3.12 venv 正常。


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
