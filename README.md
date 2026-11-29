> 📡 **free trading signals — daily picks** · [open →](https://194-242-56-10.sslip.io/m/gh)

# DeepSeek HARNESS Quant

A natural-language-driven A-share quant system. Low frequency. Subjective decisions + hard-coded engine + data adjudication.

AI does not predict individual stocks. This is a hard constraint, not an option.

```
Driver layer     Language model      Control · factor mining · audit · niu-san distillation
Execution layer  Hard-coded engine   Scoring · backtest · risk control · scanning (deterministic Python, reproducible)
Fact layer       Data system         PIT · T+1 · year-by-year coverage checks (falsifiable)
```

## Connecting to the DeepSeek API

Once the API is connected, the language model takes over the driver layer. Control, factor mining, auditing, and live modding all unlock. Without it, you only get the hard-coded engine — no AI.

```bash
# 1. Get a Key
#    https://platform.deepseek.com/api_keys

# 2. Copy the credentials template and fill in the Key
copy harness\home\.credentials.yaml.example harness\home\.credentials.yaml
#    Edit .credentials.yaml:
#    DEEPSEEK_API_KEY: sk-<your-key>

# 3. Launch and open the control page
python launcher.py
#    http://127.0.0.1:8787/control
```

Once connected, just talk to it:

- **Control the system**: send "1" to trigger autonomous progression (audit / fix / archive — the system evolves itself)
- **Mine factors**: say "research retail-sentiment quantification" (研究散户情绪量化) — the AI breaks down the hypothesis → generates factors → nine-step validation → pool or falsify
- **Audit**: have the AI check itself for lookahead bias, coverage, collinearity, and overfitting
- **Niu-san**: converse with 7 niu-san personas to pick stocks; decisions automatically enter the forward pool for validation
- **Modding**: hot-reload dynamic Cordis plugins; change system behavior at runtime without recompiling

Other data sources (Tushare, etc.) — after connecting, let the AI guide you through them. Core logic: connect the AI's API first, and the AI helps you connect the rest.

## Architecture

| Module | Responsibility |
|---|---|
| data/ | Data fetching + local cache + Point-in-Time (cache.py is the sole read interface) |
| factors/ | Factor engine + opportunity scanning + forward pool (five pools verified at T+1/5/20/60) |
| strategy/ | Decision chain (L0 timing → L2 Pitch approval → T+1 execution) + portfolio construction |
| risk/ | Seven risk controls (data audit / factor health / FRC landmine screening / Beneish / auction / single-factor / L0 gating) |
| backtest/ | Backtest engine (T+1 open / limit-up board filtering / cost model / conclusion grading) |
| etf/ | ETF mapping (strategy exposure → tradable allocation) |
| deck/ ui_v2/ | Web decision terminal (9 pages, zero hard-coding in the frontend) |
| harness/ | DeepSeek HARNESS runtime (AI console / niu-san bridge / dynamic plugins) |
| config/ | Strategy registry / ETF pool / thresholds, all configuration-driven + .example templates |

## Factors

123+ factors, all empirically validated locally on A-shares (PIT / T+1 / by year). Nine-step pool entry, 17+ falsifications on file.

| Dimension | Representative | Empirical result |
|---|---|---|
| Turnover | turn_mid_prox / turnover / turn_std20 | turn_mid_prox ICIR 0.87 |
| Low volatility | lowvol / std20 / downside_vol | Mainstay of defensive core holdings |
| Reversal | reversal20 / o2c intraday reversal family | limup_ex_5 ICIR 1.24 |
| Liquidity | amihud | 0.43, long-short Sharpe 1.12 |
| Lottery/skewness | max_ret20 / skew20 / rmax | max_ret20 0.64 |
| Amplitude/momentum | amp20 / open_prem_20 | open_prem_20 0.96 |
| Low-frequency fundamentals | f_score / sue / accruals / asset_growth / bp | f_score 120-day 0.49 |
| Short-term limit up/down | limit_up_* / consec_limit_down | Limit-down landmine screening 0.97 |
| Institutional behavior | lhb_jg_cnt_20 / shebao_chg | lhb 0.90 |
| Industry level | ind_crowd_60 / ind_rs_20 | Crowding 0.30 |
| Alpha101 | alpha015 / alpha050 / alpha006 / alpha003 / alpha044 | alpha015 0.76 |

Sources: academic replication · open-source strategy library reproduction · event-driven empirical work · niu-san distillation · AI automated mining · institutional capital behavior.

## Skills

12 skill files packaging methodologies + assets + lessons learned, loaded by the AI on demand.

- Factor mining: factor-mining-workflow · alpha-gpt-factor-mining · alpha-gpt-researcher · backtest-acceptance
- Niu-san distillation: niu-san-distillation + 林园 / 陈小群 / 章盟主 / 赵老哥 / 炒股养家 / 冯柳
- System maintenance: github-maintainer

## Installation and Running

```bash
# From source
pip install -r requirements.txt
python scripts/build_demo_db.py      # generate demo data
python launcher.py                   # deck:8787 + HARNESS:3080

# Single file
QuantDeck.exe                        # double-click to run, opens the browser automatically

# Full package
DSHQuant-v1.0.8-Release.zip          # unzip and run, includes the HARNESS runtime
```

Requirements: Python

---

**📡 free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
