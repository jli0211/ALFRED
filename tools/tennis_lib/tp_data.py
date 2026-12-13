"""Read-only access to TennisPrediction data as pandas DataFrames.

Runs inside TennisPrediction's own venv (pandas/matplotlib), launched by ALFRED's tennis tool.
Every database is opened with mode=ro + query_only, and the whole process runs in a macOS
sandbox that blocks network and any file writes outside ALFRED's output folder.

Profit numbers come from TennisPrediction's own persisted strategy replays (Control Center
analysis runs, real fee model, taker fills) and the paper-trading ledger. Nothing here
re-implements betting math.
"""
from __future__ import annotations

import json
import os
import sqlite3
from functools import lru_cache
from pathlib import Path

import pandas as pd

# Dark quant-dashboard theme for every chart, including custom analysis scripts.
from tp_charts import BG, GREEN, RED, SERIES, TEXT, MUTED, style_ax, signed, pnl_color  # noqa: F401

ROOT = Path(os.environ.get("TP_ROOT", Path.home() / "GitHub" / "TennisPrediction"))
OUT = Path(os.environ.get("ALFRED_OUT", "."))
RUNS = ROOT / "outputs" / "control_center_analysis" / "runs"
TRACKING_DB = ROOT / "phase10h" / "data" / "tracking.db"
LEDGER_DB = ROOT / "phase10h" / "data" / "paper_trading" / "observation_ledger.db"
HISTORICAL_CSV = ROOT / "outputs" / "surface_study_2026-12-08" / "data" / "rows.csv"

SCENARIOS = {"E1_DT": "primary: in-play only, verified taker fee",
             "E1": "pre-match + in-play, verified fee",
             "E2": "stress: 2x fee, 2 adverse ticks, half size"}


def _cached(name: str, key: str, build) -> pd.DataFrame:
    """Reuse a parquet copy in ALFRED's output folder while `key` (source file sizes/mtimes) is unchanged."""
    cache = OUT / ".cache"
    pq, kf = cache / f"{name}.parquet", cache / f"{name}.key"
    try:
        if pq.exists() and kf.exists() and kf.read_text() == key:
            return pd.read_parquet(pq)
    except Exception:
        pass
    df = build()
    try:
        cache.mkdir(parents=True, exist_ok=True)
        df.to_parquet(pq, index=False)
        kf.write_text(key)
    except Exception:
        pass  # caching is optional
    return df


def _file_key(*paths: Path) -> str:
    parts = []
    for p in paths:
        for q in (p, Path(str(p) + "-wal")):
            if q.exists():
                st = q.stat()
                parts.append(f"{q.name}:{st.st_size}:{st.st_mtime_ns}")
    return "|".join(parts)


def _ro(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(str(path))
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
    c.execute("PRAGMA query_only=1")
    return c


def _q(path: Path, sql: str, params=()) -> pd.DataFrame:
    with _ro(path) as c:
        return pd.read_sql_query(sql, c, params=params)


def _dates(df: pd.DataFrame, col: str = "date", start=None, end=None) -> pd.DataFrame:
    if start is not None:
        df = df[df[col] >= pd.Timestamp(start)]
    if end is not None:
        df = df[df[col] <= pd.Timestamp(end)]
    return df


# ── Matches tracked live (Oct 20 - Nov 22 2026) ──────────────────────────────

@lru_cache(maxsize=1)
def matches() -> pd.DataFrame:
    """One row per tracked match: session_id, date, players, tournament, surface, best_of, round, winner side."""
    df = _q(TRACKING_DB,
            "SELECT session_id, scheduled_time, player_a_name, player_b_name, tournament, surface, best_of, "
            "round, final_winner_side FROM sessions")
    df["date"] = pd.to_datetime(df["scheduled_time"], utc=True, errors="coerce").dt.tz_localize(None).dt.normalize()
    df["players"] = df["player_a_name"] + " vs " + df["player_b_name"]
    return df.drop(columns=["scheduled_time"])


# ── Strategy replays (backtests) ─────────────────────────────────────────────

@lru_cache(maxsize=1)
def _runs() -> pd.DataFrame:
    """Latest COMPLETED, non-preview analysis run per match session (same rule as Control Center aggregate)."""
    rows = []
    for d in RUNS.iterdir():
        mf = d / "manifest.json"
        if not mf.exists():
            continue
        m = json.loads(mf.read_text())
        if m.get("status") != "COMPLETED" or m.get("preview_only"):
            continue
        rows.append({"run_id": m["run_id"], "session_id": m["session_id"], "started_utc": m.get("started_utc") or ""})
    runs = pd.DataFrame(rows).sort_values("started_utc")
    return runs.drop_duplicates("session_id", keep="last").reset_index(drop=True)


@lru_cache(maxsize=1)
def _replay_rows() -> pd.DataFrame:
    runs = _runs()
    key = "|".join(f"{r}:{(RUNS / r / 'result.json').stat().st_mtime_ns if (RUNS / r / 'result.json').exists() else 0}"
                   for r in sorted(runs["run_id"]))
    return _cached("replays", key, _build_replay_rows)


def _build_replay_rows() -> pd.DataFrame:
    rows = []
    for r in _runs().itertuples():
        p = RUNS / r.run_id / "result.json"
        if not p.exists():
            continue
        res = json.loads(p.read_text())
        q = res["quality"]["classification"]
        summ = res["summary"]
        base = {"session_id": r.session_id, "run_id": r.run_id,
                "date_utc": summ.get("actual_start_utc") or summ.get("scheduled_time"),
                "tournament": summ.get("tournament"), "surface": summ.get("surface"), "winner": summ.get("winner"),
                "quality": q, "research_valid": q in ("RESEARCH_VALID", "RESEARCH_VALID_WITH_RESTRICTIONS")}
        for st in res["strategies"]:
            for scen, sc in (st.get("scenarios") or {}).items():
                if not sc or "error" in sc:
                    continue
                rows.append({**base, "strategy_id": st["strategy_id"], "name": st["name"],
                             "research_status": st["research_status"], "scenario": scen,
                             **{k: sc.get(k) for k in ("eligible_signals", "entries", "contracts", "capital_committed",
                                                       "fees", "gross_pnl", "net_pnl", "return_on_committed_capital",
                                                       "settled_wins", "settled_losses", "max_loss_exposure")}})
    df = pd.DataFrame(rows)
    df["start"] = pd.to_datetime(df["date_utc"], utc=True, errors="coerce").dt.tz_localize(None)
    df["date"] = df["start"].dt.normalize()
    return df.drop(columns=["date_utc"])


def _match_strategy(df: pd.DataFrame, strategy, id_col="strategy_id", name_col="name") -> pd.DataFrame:
    """Exact id match first, then id prefix, then substring of id or name (all case-insensitive)."""
    wanted = [strategy] if isinstance(strategy, str) else list(strategy)
    ids = df[id_col].astype(str)
    mask = pd.Series(False, index=df.index)
    for w in wanted:
        wl = w.lower()
        m = ids.str.lower() == wl
        if not m.any():
            m = ids.str.lower().str.startswith(wl)
        if not m.any():
            m = ids.str.contains(w, case=False, regex=False)
            if name_col and name_col in df:
                m |= df[name_col].astype(str).str.contains(w, case=False, regex=False)
        mask |= m
    return df[mask]


def replay_pnl(strategy: str | list | None = None, scenario: str | None = "E1_DT", start=None, end=None,
               include_archived: bool = False, valid_only: bool = False) -> pd.DataFrame:
    """Per-match, per-strategy backtest results from TennisPrediction's strategy replays (same data and rules as the
    Control Center 'aggregate' view). One row per strategy per match.
    Columns: date, start, session_id, players, tournament, surface, round, winner, quality, research_valid,
    strategy_id, name, research_status, scenario, eligible_signals, entries, contracts, capital_committed, fees,
    gross_pnl, net_pnl, return_on_committed_capital, settled_wins, settled_losses, max_loss_exposure.
    Each strategy is a separate hypothetical $1,000 account per match; never add different strategies together.
    ARCHIVED strategies are excluded unless include_archived=True. scenario=None returns all scenarios."""
    df = _replay_rows()
    if not include_archived:
        df = df[df["research_status"] != "ARCHIVED"]
    if valid_only:
        df = df[df["research_valid"]]
    if scenario:
        df = df[df["scenario"] == scenario]
    if strategy:
        df = _match_strategy(df, strategy)
    df = df.merge(matches()[["session_id", "players", "round"]], on="session_id", how="left")
    cols = ["date", "start", "session_id", "players", "tournament", "surface", "round", "winner", "quality",
            "research_valid", "strategy_id", "name", "research_status", "scenario", "eligible_signals", "entries",
            "contracts", "capital_committed", "fees", "gross_pnl", "net_pnl", "return_on_committed_capital",
            "settled_wins", "settled_losses", "max_loss_exposure"]
    return _dates(df[cols], start=start, end=end).sort_values(["start", "session_id", "strategy_id"]).reset_index(drop=True)


def replay_entries(strategy: str | None = None, scenario: str = "E1_DT", start=None, end=None) -> pd.DataFrame:
    """Individual hypothetical trades from the replays: t (entry time), side, model_p, bid, ask, contracts, capital,
    fees, settlement (WIN/LOSS), net_pnl, plus match info."""
    frames = []
    for r in _runs().itertuples():
        p = RUNS / r.run_id / "entries.csv"
        if p.exists():
            df = pd.read_csv(p)
            df["session_id"] = r.session_id
            frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    if scenario:
        df = df[df["scenario"] == scenario]
    if strategy:
        df = _match_strategy(df, strategy, id_col="strategy", name_col=None)
    df["t"] = pd.to_datetime(df["t"], utc=True, errors="coerce").dt.tz_localize(None)
    df = df.merge(matches()[["session_id", "date", "players", "tournament", "surface"]], on="session_id", how="left")
    return _dates(df, start=start, end=end).reset_index(drop=True)


def strategies(scenario: str = "E1_DT", include_archived: bool = False) -> pd.DataFrame:
    """Every strategy with replay results: strategy_id, name, research_status, matches, entries, net_pnl,
    capital_committed, return_on_committed, hit_rate (settled wins / (wins+losses)), max_drawdown (cumulative, by date)."""
    df = replay_pnl(scenario=scenario, include_archived=include_archived)
    out = []
    for (sid, name, status), g in df.groupby(["strategy_id", "name", "research_status"], dropna=False):
        g = g.sort_values(["start", "session_id"])
        cum = g["net_pnl"].cumsum()
        w, l = g["settled_wins"].sum(), g["settled_losses"].sum()
        cap = g["capital_committed"].sum()
        out.append({"strategy_id": sid, "name": name, "research_status": status, "matches": len(g),
                    "entries": int(g["entries"].sum()), "net_pnl": g["net_pnl"].sum(), "capital_committed": cap,
                    "return_on_committed": g["net_pnl"].sum() / cap if cap > 0 else None,
                    "hit_rate": w / (w + l) if (w + l) else None,
                    "max_drawdown": float((cum.cummax().clip(lower=0) - cum).max()) if len(g) else 0.0})
    return pd.DataFrame(out).sort_values("net_pnl", ascending=False).reset_index(drop=True)


# ── Paper-trading accounts (live paper ledger, Oct 25 - Nov 22 2026) ─────────

def paper_accounts() -> pd.DataFrame:
    """Each $1,000 paper account: account_id, label, cash, reserved, realized_total, fees_total, max drawdown,
    fills, wins, losses, halted. equity ~= cash + reserved."""
    df = _q(LEDGER_DB,
            "SELECT account_id, label, track, initial_capital, cash, reserved, realized_total, fees_total, "
            "max_drawdown_carrying, n_fills, n_wins, n_losses, halted, halt_reason, updated_utc FROM accounts")
    df["equity"] = df["cash"] + df["reserved"]
    df["profit"] = df["equity"] - df["initial_capital"]
    return df.sort_values("profit", ascending=False).reset_index(drop=True)


def paper_equity(account: str | None = None, start=None, end=None) -> pd.DataFrame:
    """Daily end-of-day equity per paper account: date, account_id, cash, carrying_equity, liquidation_equity,
    open_exposure. account matches on a case-insensitive substring of account_id."""
    sql = ("SELECT e.account_id, e.ts_utc, e.cash, e.carrying_equity, e.liquidation_equity, e.open_exposure "
           "FROM equity_curve e JOIN (SELECT account_id, substr(ts_utc,1,10) d, MAX(id) mid FROM equity_curve "
           "GROUP BY account_id, d) last ON e.id = last.mid")
    df = _cached("paper_equity", _file_key(LEDGER_DB), lambda: _q(LEDGER_DB, sql)).copy()
    if account:
        df = df[df["account_id"].str.contains(account, case=False, regex=False)]
    df["date"] = pd.to_datetime(df["ts_utc"].str[:10])
    return _dates(df.drop(columns=["ts_utc"]), start=start, end=end).sort_values(["account_id", "date"]).reset_index(drop=True)


def paper_settlements(account: str | None = None, start=None, end=None) -> pd.DataFrame:
    """Settled paper positions: date, account_id, market_ticker, result, payout, realized."""
    df = _q(LEDGER_DB, "SELECT account_id, ts_utc, market_ticker, result, payout, realized FROM settlements")
    if account:
        df = df[df["account_id"].str.contains(account, case=False, regex=False)]
    df["date"] = pd.to_datetime(df["ts_utc"].str[:10])
    return _dates(df, start=start, end=end).sort_values("date").reset_index(drop=True)


def short_account(account_id: str) -> str:
    """CANDIDATE_X06_BAND_PLUS_PREMATCH_GUARD_1000_OBSERVATION -> X06; SYSTEM_A_PLUS_1000_OBSERVATION -> A_PLUS."""
    import re
    core = re.sub(r"^(CANDIDATE|SYSTEM|SHADOW|FROZEN)_", "", account_id)
    core = re.sub(r"_\d+_(OBSERVATION|PAPER|LIVE)$", "", core)
    first = core.split("_")[0]
    return first if re.fullmatch(r"[A-Z]+\d+[A-Z]?", first) else core


def briefing_summary(stale_after_days: int = 2, alert_below_peak: float = 0.08) -> None:
    """Print a few exact, plain-English lines about paper trading for the morning briefing."""
    acc = paper_accounts()
    if acc.empty:
        print("No paper accounts found.")
        return
    last = pd.to_datetime(acc["updated_utc"].max(), utc=True)
    now = pd.Timestamp.now(tz="UTC")
    idle_days = (now - last).days
    lead = acc.iloc[0]
    total = acc["profit"].sum()
    halted = acc[acc["halted"] == 1]
    standing = (f"{len(acc)} accounts, combined {signed(total)}; best {short_account(lead.account_id)} "
                f"at ${lead.equity:,.0f} ({signed(lead.profit)}); "
                f"lowest {short_account(acc.iloc[-1].account_id)} at ${acc.iloc[-1].equity:,.0f} ({signed(acc.iloc[-1].profit)}); "
                f"every account started at $1,000")
    if idle_days >= stale_after_days:
        print(f"Paper trading has had no updates since {last:%b %-d} ({idle_days} days ago) - "
              f"the paper service looks stopped, so these are final numbers.")
        print(f"Final standing: {standing}.")
    else:
        eq = paper_equity()
        days = sorted(eq["date"].unique())
        if len(days) >= 2:
            today_eq = eq[eq["date"] == days[-1]].set_index("account_id")["carrying_equity"]
            prev_eq = eq[eq["date"] == days[-2]].set_index("account_id")["carrying_equity"]
            chg = (today_eq - prev_eq).dropna().sort_values()
            print(f"Since yesterday: combined {signed(chg.sum())}; best {short_account(chg.index[-1])} "
                  f"{signed(chg.iloc[-1])}; worst {short_account(chg.index[0])} {signed(chg.iloc[0])}.")
        st = paper_settlements()
        st = st[pd.to_datetime(st["ts_utc"], utc=True) >= last - pd.Timedelta(hours=24)]
        if len(st):
            matches = st["market_ticker"].nunique()
            wins = (st["result"] == "yes").sum()
            print(f"Settled in the last 24h: {matches} match(es), {wins} winning / {len(st) - wins} losing positions "
                  f"across accounts.")
        print(f"Standing: {standing}.")
    if len(halted):
        print("ALERT halted: " + ", ".join(f"{short_account(a)} ({r or 'no reason'})"
                                           for a, r in zip(halted.account_id, halted.halt_reason)) + ".")
    # alert only on accounts that are *currently* well below their peak (not a drawdown long since recovered)
    eq = paper_equity()
    g = eq.groupby("account_id")["carrying_equity"]
    below = (1 - g.last() / g.max()).sort_values(ascending=False)
    deep = below[below >= alert_below_peak]
    if len(deep):
        print(f"ALERT now {alert_below_peak:.0%}+ below peak: " + ", ".join(f"{short_account(a)} (-{d:.1%})" for a, d in deep.items()) + ".")


# ── Historical model vs market (Apr 12 - Sep 26 2026) ────────────────────────

def historical() -> pd.DataFrame:
    """Pre-match model vs Kalshi market, one row per match: date, tournament, round, surface, best_of, a, b,
    y_a (1 if A won), p_model_a, p_mkt_a, ask_a, ask_b, spread_a, split (dev/val/test)."""
    df = pd.read_csv(HISTORICAL_CSV)
    df["date"] = pd.to_datetime(df["quote_utc"], utc=True, errors="coerce").dt.tz_localize(None).dt.normalize()
    return df


# ── Ready-made reports (prefer these: one call prints numbers and saves a chart) ──

def _window(start=None, end=None, days=None, latest=None) -> tuple:
    """Resolve the date window. days=N means the last N days that HAVE data: if today is past the end of the
    data, the window ends on the last data date instead of today."""
    note = ""
    today = pd.Timestamp.today().normalize()
    latest = pd.Timestamp(latest).normalize() if latest is not None else today
    if days:
        stop = pd.Timestamp(end) if end else min(today, latest)
        if not end and today > latest:
            note = (f"Note: the data ends {latest:%Y-%m-%d}, so I used the last {days} days of data "
                    f"instead of the {days} days before today ({today:%Y-%m-%d}).")
        return stop - pd.Timedelta(days=days - 1), stop, note
    return (pd.Timestamp(start) if start else None), (pd.Timestamp(end) if end else None), note


def _money(x) -> str:
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def strategy_report(strategy, start=None, end=None, days=None, scenario="E1_DT", chart=True) -> pd.DataFrame:
    """Backtest result of one strategy (or a list) over a period: prints net profit, matches, entries, hit rate,
    return on capital, fees, best/worst match, max drawdown; saves a cumulative-profit chart.
    days=30 means "the last 30 days of available data". Example: t.strategy_report("X06", days=30)"""
    allrows = replay_pnl(strategy, scenario=scenario)
    if allrows.empty:
        print(f"No strategy matches '{strategy}'. Known ids: " + ", ".join(strategies()["strategy_id"]))
        return allrows
    s, e, note = _window(start, end, days, latest=allrows["date"].max())
    df = _dates(allrows, start=s, end=e)
    if note:
        print(note)
    rng = f"{df['date'].min():%Y-%m-%d} to {df['date'].max():%Y-%m-%d}" if len(df) else "n/a"
    print(f"Period: {rng}   Scenario: {scenario} ({SCENARIOS.get(scenario, '')})")
    stats = {}
    for sid, g in df.groupby("strategy_id"):
        g = g.sort_values(["start", "session_id"])
        cum = g["net_pnl"].cumsum()
        w, l = int(g["settled_wins"].sum()), int(g["settled_losses"].sum())
        cap = g["capital_committed"].sum()
        traded = g[g["entries"] > 0]
        best, worst = g.loc[g["net_pnl"].idxmax()], g.loc[g["net_pnl"].idxmin()]
        dd = float((cum.cummax().clip(lower=0) - cum).max())
        print(f"\n{sid}  ({g['name'].iloc[0]})")
        print(f"  Net profit:        {_money(g['net_pnl'].sum())}  (hypothetical, $1,000 illustrative bankroll per match)")
        print(f"  Matches:           {len(g)} evaluated, {len(traded)} traded, {int(g['entries'].sum())} entries")
        print(f"  Hit rate:          {w}/{w + l} = {w / (w + l):.0%}" if (w + l) else "  Hit rate:          no settled trades")
        print(f"  Capital committed: {_money(cap)}   Return on committed: {g['net_pnl'].sum() / cap:.1%}" if cap > 0 else "  Capital committed: $0.00")
        print(f"  Fees:              {_money(g['fees'].sum())}")
        print(f"  Best match:        {_money(best.net_pnl)}  {best.players} ({best.date:%b %-d})")
        print(f"  Worst match:       {_money(worst.net_pnl)}  {worst.players} ({worst.date:%b %-d})")
        print(f"  Max drawdown:      {_money(dd)}")
        stats[sid] = {"net": g["net_pnl"].sum(), "dd": dd, "matches": f"{len(traded)}/{len(g)}",
                      "hit": f"{w / (w + l):.0%}" if (w + l) else "n/a",
                      "ret": f"{g['net_pnl'].sum() / cap:+.1%}" if cap > 0 else "n/a"}
    if df.empty:
        print("No matches in that period.")
    if chart and not df.empty:
        from tp_charts import strategy_chart
        fig = strategy_chart(df, rng, scenario, stats)
        save_chart(fig, f"strategy_{'_'.join(df['strategy_id'].unique())[:40]}")
    return df


def compare_strategies(top=10, start=None, end=None, days=None, scenario="E1_DT", by="net_pnl", only=None,
                       chart=True) -> pd.DataFrame:
    """Rank strategies over a period and print a table (net profit, matches, entries, hit rate, return, drawdown);
    saves a bar chart. by = net_pnl | hit_rate | return_on_committed | max_drawdown | entries.
    only = list of strategy ids/name parts to restrict to. Example: t.compare_strategies(top=5, days=30)"""
    allrows = replay_pnl(only, scenario=scenario) if only else replay_pnl(scenario=scenario)
    s, e, note = _window(start, end, days, latest=allrows["date"].max())
    df = _dates(allrows, start=s, end=e)
    if note:
        print(note)
    rows = []
    for (sid, name), g in df.groupby(["strategy_id", "name"]):
        g = g.sort_values(["start", "session_id"])
        cum = g["net_pnl"].cumsum()
        w, l = g["settled_wins"].sum(), g["settled_losses"].sum()
        cap = g["capital_committed"].sum()
        rows.append({"strategy_id": sid, "net_pnl": g["net_pnl"].sum(), "matches": len(g), "entries": int(g["entries"].sum()),
                     "hit_rate": w / (w + l) if (w + l) else float("nan"),
                     "return_on_committed": g["net_pnl"].sum() / cap if cap > 0 else float("nan"),
                     "max_drawdown": float((cum.cummax().clip(lower=0) - cum).max())})
    out = pd.DataFrame(rows).sort_values(by, ascending=(by == "max_drawdown")).head(top).reset_index(drop=True)
    rng = f"{df['date'].min():%Y-%m-%d} to {df['date'].max():%Y-%m-%d}" if len(df) else "n/a"
    print(f"Period: {rng}   Scenario: {scenario}   Ranked by {by} (hypothetical backtests, each strategy separate)")
    for i, r in out.iterrows():
        hr = f"{r.hit_rate:.0%}" if r.hit_rate == r.hit_rate else "n/a"
        ret = f"{r.return_on_committed:.1%}" if r.return_on_committed == r.return_on_committed else "n/a"
        print(f"{i + 1:>2}. {r.strategy_id:<34} {_money(r.net_pnl):>10}  matches {r.matches:>3}  entries {r.entries:>3}  "
              f"hit {hr:>4}  return {ret:>6}  max DD {_money(r.max_drawdown)}")
    if chart and len(out):
        from tp_charts import compare_chart
        save_chart(compare_chart(out.dropna(subset=[by]), by, rng, scenario), f"compare_{by}")
    return out


def paper_report(account=None, start=None, end=None, days=None, chart=True) -> pd.DataFrame:
    """Paper-trading accounts over a period: prints start/end equity and profit per account; saves equity curves.
    account = part of an account id (e.g. "X06"), a list, or None for all. Example: t.paper_report("X06", days=30)"""
    eq = paper_equity()
    if account:
        names = [account] if isinstance(account, str) else list(account)
        eq = eq[eq["account_id"].apply(lambda a: any(n.lower() in a.lower() for n in names))]
    s, e, note = _window(start, end, days, latest=eq["date"].max() if len(eq) else None)
    eq = _dates(eq, start=s, end=e)
    if note:
        print(note)
    if eq.empty:
        print("No paper equity data for that account/period.")
        return eq
    rng = f"{eq['date'].min():%Y-%m-%d} to {eq['date'].max():%Y-%m-%d}"
    print(f"Paper accounts, {rng} (each started at $1,000):")
    rows = []
    for acct, g in eq.groupby("account_id"):
        g = g.sort_values("date")
        a, b = g["carrying_equity"].iloc[0], g["carrying_equity"].iloc[-1]
        rows.append((acct, a, b))
    for acct, a, b in sorted(rows, key=lambda r: r[2] - r[1], reverse=True):
        print(f"  {acct:<58} {_money(a)} -> {_money(b)}  ({'+' if b >= a else ''}{_money(b - a)})")
    if chart:
        from tp_charts import paper_chart
        save_chart(paper_chart(eq, rng), "paper_equity")
    return eq


# ── Helpers ──────────────────────────────────────────────────────────────────

def data_ranges() -> dict:
    """Date coverage of each dataset."""
    def rng(s):
        s = s.dropna()
        return f"{s.min():%Y-%m-%d} to {s.max():%Y-%m-%d}" if len(s) else "empty"
    return {"strategy_replays (backtests)": rng(_replay_rows()["date"]),
            "tracked_matches": rng(matches()["date"]),
            "paper_equity": rng(paper_equity()["date"]),
            "historical": rng(historical()["date"])}


def save_chart(fig, name: str) -> str:
    """Save a matplotlib figure into ALFRED's output folder and print its path (ALFRED opens it)."""
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)[:60] or "chart"
    path = OUT / f"{safe}.png"
    fig.savefig(path, dpi=170, facecolor=BG)
    print(f"CHART: {path}")
    return str(path)
