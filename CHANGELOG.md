# 更新日志

## v1.1.2（2026-09-01）

- ★ macOS 迁移适配：新增 launchd 计划任务安装脚本（`scripts/install_launchd.sh`）、
  Tailscale 专线接入脚本（`scripts/dsh-tailscale-proxy.py` / `scripts/dsh-web-tailscale.sh`，
  路径均支持环境变量覆盖）、一键启动脚本（`启动.sh`）、迁移指南（`docs/迁移到macOS.md`）
- ★ 代码质量审查与关键修复（全量审查报告见本地 `.review_tmp/`）：
  - 回测前视偏差修复：`strategy/sim_tracks.py` 配置轨改用上一完整月仓位（T+1 口径）
  - 风控闸门 fail-closed：`risk/fake_signal_flags.py` DB 故障时不再静默 PASS，记录日志并返回 ERROR
  - 数据源口径对齐：`data/fetch_quality_akshare.py` cfo_to_np/cfo_to_or 改为比值口径、
    pub_date 不再写报告期（避免 PIT 前视）
  - 修复 `risk/type_stop_rules.py` 重复的 event 配置键、`data/daily_pipeline.py` 周末锁残留、
    `dev_auto.py` macOS 熔断失效（接入 launchctl disable/enable）、
    `data/incremental_daily_tushare.py` bar_meta 未更新的集成缺口、`deck/live_api.py` 混合路径分隔符
- ➕ 新增 AkShare 财务质量补拉器（`data/fetch_quality_akshare.py`）、复元数据源
  （`data/fetcher_fuyao.py` / `data/incremental_daily_fuyao.py`）、新技能（factor-mining-workflow 等）

## v1.1.1（2026-08-19）

- ★ 日线增量免费源兜底恢复（用户反馈：Tushare 未配置的机器上「更新全域数据」推不动交易日）：
  - `data/daily_pipeline.py` 新增 `run_daily_increment()`（配置驱动双通道）：
    Tushare 已配置（`params.yaml` token/api_url 非占位符）→ 秒级优先，失败按 08-14 口径跳过；
    **Tushare 未配置 → 自动走免费源 baostock（主）→ akshare（备）全市场补拉**，不再静默跳过
  - `data/manual_update_worker.py`（门户「更新全域数据」按钮）接入同一逻辑
  - `data/incremental_daily.py` 新增 `--source baostock|akshare|auto`（auto 按
    `config/params.yaml` `data.sources.daily_primary` 解析）
  - 回归验证：语法检查通过、双免费源小样本烟测通过（08-18 收盘两源交叉一致）、
    全市场补拉跑通、门户接口全 200

## v1.1.0（2026-08-18）

- ★ UI 全面改版为 Claude.ai 浅色奶油风（参考 claude.ai 页面）：
  - 配色：暖象牙 #FAF9F5 画布 + 白卡片 + 陶土橘 #D97757 强调（去除深蓝紫渐变体系）
  - 字体：标题衬线（Lora / Noto Serif SC / 系统宋体栈），正文无衬线，数字 tabular-nums 等宽
  - 除英文外全部思源宋体：中文 + 数字 → Source Han Serif；数字用自托管子集字体
    `ui_v2/assets/fonts/dsq-digits.woff2`（从本机 SourceHanSerif-VF 提取，15 字形、保留
    wght 变量轴 → 100-900 全字重真实渲染、天然等宽不破坏表格对齐）；
    英文字母保持 Helvetica Neue（正文）/ Lora（标题）
  - 组件：侧栏浅色化（白底 active + 陶土橘竖条）、KPI/卡片/表格/徽章/按钮全量适配
  - 语义色保留：A 股红涨绿跌（哑光 #D1493C / #2F7D4F），12 页 + 索引全部回归 200、零 JS 报错
  - 数据链路零改动（纯展示层，符合动态化铁律例外条款）

## v1.0.9（2026-08-16）

- 牛散量化决策台（6 位牛散人格 + 全量数据快照）
- 排名引擎量价四强升级
- 控制页会话管理（筛选/删除/恢复）
- 同源代理稳定性
- ETF 嵌入排版修复

## v1.0.0（2026-08-16）

首个开源发布版本基线（代码 + HARNESS 运行时 + 演示数据 + 更新机制）。

- 全功能：Pitch 决策链 / 因子引擎 / 五池远期验证（含牛散主观）/ ETF 映射 / 全站 UI
- HARNESS 深度嵌入（桥接插件 + 7 空白牛散 skill + API Key 接入点）
- 动态化铁律落地：回测策略外部注册（config/strategies.yaml）、ETF 候选池配置化（config/etf_pool.yaml）
- 回测验收标准 skill（backtest-acceptance）
- 更新机制：scripts/update.py（manifest 驱动覆盖，用户配置/数据保护，应用前自动备份）

更新方式：见 docs/更新与发布.md
