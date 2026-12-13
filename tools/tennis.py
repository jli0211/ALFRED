# tools/tennis.py
# Read-only analyst for the TennisPrediction project.
#
# How it stays read-only: every piece of code runs in TennisPrediction's own venv inside a macOS sandbox
# (tennis_lib/sandbox.sb) that blocks the network and any file writes outside ALFRED's outputs/tennis folder.
# Databases are opened with mode=ro. Profit numbers come from the project's own strategy replays and paper
# ledger via tennis_lib/tp_data.py; the model only filters, aggregates, and plots them.
import ast, json, os, re, subprocess, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from brain.registry import register, register_category

register_category("tennis", 'The user\'s TennisPrediction project: tennis match win predictions (player A vs B), betting/trading '
                  'strategy backtests and profit/P&L, paper-trading accounts and bankroll, Kalshi market vs model, '
                  'charts/graphs/visualizations of any of that ("how did X06 do last month", "graph profit by strategy").')

HERE = Path(__file__).resolve().parent
LIB = HERE / "tennis_lib"
OUT = HERE.parent / "outputs" / "tennis"

_llm = None
_cfg = {"root": str(Path.home() / "GitHub" / "TennisPrediction")}
_context_cache: str | None = None
_context_lock = __import__("threading").Lock()

def init(llm, config: dict | None = None):
    global _llm
    _llm = llm
    _cfg.update({k: v for k, v in (config or {}).items() if v})
    # warm the strategy list + data cache in the background so the first question is fast
    import threading
    threading.Thread(target=lambda: _root().exists() and _context(), daemon=True).start()

def _root() -> Path:
    return Path(os.path.expanduser(_cfg["root"]))

def _python() -> str:
    return os.path.expanduser(_cfg.get("python") or str(_root() / ".venv" / "bin" / "python"))

# ── Sandboxed runner ──────────────────────────────────────────────────────────

def _run(args: list[str], timeout: int = 180, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run TennisPrediction's Python inside the read-only sandbox, with cwd = ALFRED's output folder."""
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = os.path.realpath(tempfile.gettempdir())
    env = {**os.environ, "ALFRED_OUT": str(OUT), "TP_ROOT": str(_root()), "PYTHONDONTWRITEBYTECODE": "1",
           "MPLBACKEND": "Agg", "MPLCONFIGDIR": str(OUT / ".mpl"),
           "PYTHONPATH": f"{LIB}{os.pathsep}{_root()}"}
    cmd = ["sandbox-exec", "-f", str(LIB / "sandbox.sb"), "-D", f"OUT={OUT}", "-D", f"TMP={tmp}", _python(), *args]
    return subprocess.run(cmd, cwd=cwd or OUT, env=env, capture_output=True, text=True, timeout=timeout)

def _run_code(code: str, name: str) -> tuple[bool, str, list[str]]:
    script = OUT / f"{name}.py"
    OUT.mkdir(parents=True, exist_ok=True)
    script.write_text(code)
    try:
        r = _run([str(script)])
    except subprocess.TimeoutExpired:
        return False, "Timed out after 180s.", []
    charts = re.findall(r"^CHART: (.+)$", r.stdout, flags=re.MULTILINE)
    if r.returncode != 0:
        err = r.stderr.strip().splitlines()
        return False, "\n".join(err[-12:]), charts
    printed = re.sub(r"^CHART: .+$\n?", "", r.stdout, flags=re.MULTILINE).strip()
    if not printed:
        return False, "The script printed nothing. Print the key numbers with labels.", charts
    return True, r.stdout.strip(), charts

# ── Context for the code-writing prompt ───────────────────────────────────────

def _api_doc() -> str:
    """Public functions of tp_data.py with signatures + docstrings, read without importing pandas here."""
    tree = ast.parse((LIB / "tp_data.py").read_text())
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            sig = ast.unparse(node.args)
            out.append(f"t.{node.name}({sig})\n    {ast.get_docstring(node) or ''}".replace("\n", "\n    "))
    return "\n".join(out)

def _context() -> str:
    """Data ranges + strategy list, fetched once per ALFRED session."""
    global _context_cache
    with _context_lock:
        if _context_cache is None:
            code = ("import tp_data as t, json\n"
                    "s = t.strategies()\n"
                    "print(json.dumps({'ranges': t.data_ranges(), 'strategies': s[['strategy_id','name','research_status']].values.tolist(),"
                    " 'accounts': t.paper_accounts()['account_id'].tolist()}))")
            ok, out, _ = _run_code(code, "_context")
            if not ok:
                return f"(could not load data context: {out})"
            d = json.loads(out.splitlines()[-1])
            strategies = "\n".join(f"  {sid}  |  {name}  |  {status}" for sid, name, status in d["strategies"])
            _context_cache = (f"Data coverage: {d['ranges']}\n"
                              f"Strategies with replay results (strategy_id | name | status):\n{strategies}\n"
                              f"Paper accounts: {', '.join(d['accounts'])}")
    return _context_cache

_RULES = """Write a short Python script that answers the request using ONLY the tp_data API below.
PREFER the ready-made reports. They print correct numbers and save a chart in one call:
  t.strategy_report("X06", days=30)                  # one strategy over the last 30 days of data
  t.strategy_report(["X06", "APLUS_A_PLUS_1"])       # several strategies, whole period, one chart
  t.compare_strategies(top=5, days=30)               # rank strategies, bar chart
  t.compare_strategies(top=10, by="hit_rate")        # by = net_pnl | hit_rate | return_on_committed | max_drawdown
  t.paper_report("X06", days=14)                     # paper account equity
"past month" = days=30, "past week" = days=7, "since Nov 1" = start="2026-11-01". Pass chart=False if no chart is wanted.
Only write custom pandas code when no report fits (e.g. by surface, by tournament, model vs market).
Rules:
- Start with: import tp_data as t, pandas as pd, matplotlib.pyplot as plt
- Read-only: never write files except charts via t.save_chart(fig, "short_name"). No network.
- Profit = net_pnl from t.replay_pnl (backtests) or paper account equity/profit. Never invent betting math.
- Each strategy is a separate hypothetical account: never add different strategies' P&L together.
- Dates: today is {today}. Data only covers the ranges below. If the request asks for a period with no data
  (e.g. "past month"), use the most recent equivalent period that HAS data, and print a line saying which
  dates you used and why.
- Print the key numbers with clear labels (totals, counts, best/worst), at most ~25 lines of output.
- If the request asks for a chart/graph/plot/visual, make one clear matplotlib chart (the dark dashboard theme is
  applied automatically). Use t.GREEN for profit and t.RED for loss (e.g. color=[t.pnl_color(v) for v in values]),
  t.SERIES[0..2] for up to 3 different series, call t.style_ax(ax) on each axis, put a short title on it, then
  t.save_chart(fig, name). For cumulative profit use .cumsum() sorted by date.
- Reply with ONLY the code in one ```python block.

tp_data API:
{api}

{context}"""

def _extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, flags=re.DOTALL)
    return (m.group(1) if m else text).strip()

# ── Tools ─────────────────────────────────────────────────────────────────────

_ROUTE = """Pick how to answer a request about tennis strategy/paper-trading data. Return ONLY JSON.
Options:
  {{"report": "strategy_report", "args": {{"strategy": "<id or list of ids>", "days": N | null, "start": "YYYY-MM-DD" | null, "end": ... , "chart": true}}}}
      profit/results of ONE or a FEW named strategies over a period
  {{"report": "compare_strategies", "args": {{"top": N, "by": "net_pnl|hit_rate|return_on_committed|max_drawdown|entries", "days": N | null, "start": null, "end": null, "chart": true}}}}
      rank/compare/best/worst strategies, AND general questions about how the software/model/system/strategies
      did or is doing overall ("how did the tennis software do in november", "how are we doing", "results this week")
  {{"report": "paper_report", "args": {{"account": "<part of account id>" | null, "days": N | null, "start": null, "end": null, "chart": true}}}}
      paper-trading accounts, equity, bankroll over time
  {{"report": "custom"}}
      anything else (breakdowns by surface/tournament/player, model vs market, distributions, odd questions)
Today is {today}. "past month" = days 30, "past week" = days 7, "past two weeks" = days 14, whole history = days null.
A date without a year ("since Oct 28") means its most recent past occurrence, e.g. {example}.
chart = true only if they ask for a graph/chart/plot/visual.
Strategy ids must come from this list (use the closest match for what the user typed):
{ids}"""

_REPORTS = {"strategy_report": {"strategy", "days", "start", "end", "chart", "scenario"},
            "compare_strategies": {"top", "by", "days", "start", "end", "chart", "scenario", "only"},
            "paper_report": {"account", "days", "start", "end", "chart"}}

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DATE_RE = re.compile(r"\b(since|after|from|starting|between|until|till|through|thru|before|to|and|on)?\s*"
                      r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?",
                      re.IGNORECASE)

def _explicit_dates(request: str) -> dict:
    """Dates the user typed ("since Oct 28", "between oct 25 and nov 1") -> start/end, deterministically."""
    today = datetime.now()
    month = _whole_month(request)
    if month:
        return month
    found = []
    for word, mon, day, year in _DATE_RE.findall(request):
        m, d = _MONTHS[mon[:3].lower()], int(day)
        y = int(year) if year else (today.year if (m, d) <= (today.month, today.day) else today.year - 1)
        found.append(((word or "").lower(), f"{y:04d}-{m:02d}-{d:02d}"))
    if not found:
        return {}
    if len(found) >= 2:
        return {"start": found[0][1], "end": found[1][1]}
    word, date = found[0]
    if word in ("until", "till", "through", "thru", "before", "to"):
        return {"end": date}
    if word == "on":
        return {"start": date, "end": date}
    return {"start": date}

_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december"]
# "in november", "for October 2025", "during march": a whole month, no day number.
# "may" needs a preposition in front, so "may I see..." isn't read as the month of May.
_WHOLE_MONTH_RE = re.compile(
    r"\b(?:(in|for|during|of|over)\s+)?(" + "|".join(_MONTH_NAMES) + r"|sept?)\b(?!\s+\d{1,2}\b)(?:\s+(\d{4}))?",
    re.IGNORECASE)

def _whole_month(request: str) -> dict:
    """A whole month -> its first and last day. "last month" / "this month" too.
    A month with no year means its most recent occurrence (in December, "november" = last month)."""
    today = datetime.now()
    text = request.lower()
    if "last month" in text:          # ("past month" stays "last 30 days")
        y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    elif "this month" in text:
        y, m = today.year, today.month
    else:
        match = next((mt for mt in _WHOLE_MONTH_RE.finditer(request)
                      if mt.group(2).lower() != "may" or mt.group(1)), None)
        if not match:
            return {}
        name = match.group(2).lower()
        m = 9 if name.startswith("sep") else _MONTH_NAMES.index(name) + 1
        y = int(match.group(3)) if match.group(3) else (today.year if m <= today.month else today.year - 1)
    last_day = (datetime(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    end = min(datetime(y, m, last_day), today)              # the current month ends today
    return {"start": f"{y:04d}-{m:02d}-01", "end": end.strftime("%Y-%m-%d")}

def _route(request: str) -> str | None:
    """Turn common requests into one ready-made report call (reliable). None = needs custom code."""
    ids = re.findall(r"^  (\S+)  \|", _context(), flags=re.MULTILINE)
    today = datetime.now()
    example = f"Oct 28 = {today.year if (today.month, today.day) >= (10, 28) else today.year - 1}-10-28"
    raw = _llm.complete(_ROUTE.format(ids="\n".join(ids), today=today.strftime("%Y-%m-%d"), example=example)
                        + f"\n\nRequest: {request}", max_tokens=150, format="json", temperature=0)
    try:
        d = json.loads(_extract_code(raw).strip().strip("`"))
    except ValueError:
        m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        try:
            d = json.loads(m.group(0)) if m else {}
        except ValueError:
            return None
    fn = d.get("report")
    if fn not in _REPORTS:
        return None
    args = {k: v for k, v in (d.get("args") or {}).items() if k in _REPORTS[fn] and v not in (None, "", [])}
    for k in ("start", "end"):  # guard: the model sometimes guesses an old year for "Oct 28"
        if isinstance(args.get(k), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", args[k]):
            y, md = int(args[k][:4]), args[k][5:]
            if y < today.year - 1:
                y = today.year if md <= today.strftime("%m-%d") else today.year - 1
                args[k] = f"{y}-{md}"
    dates = _explicit_dates(request)
    if dates:  # what the user typed wins over the model's guess
        args.pop("days", None); args.pop("start", None); args.pop("end", None)
        args.update(dates)
    if fn == "strategy_report" and not args.get("strategy"):
        return None
    call = ", ".join(f"{k}={v!r}" for k, v in args.items())
    return f"import tp_data as t\nt.{fn}({call})\n"

def _tennis_analyze(request: str) -> str:
    if not _root().exists():
        return f"I can't find TennisPrediction at {_root()} (set tennis.root in config.yaml)."
    name = "analysis_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    output, charts, ok = "", [], False
    code = _route(request)
    if code:  # fast, reliable path: one ready-made report
        ok, output, charts = _run_code(code, name)
    if not ok:  # custom analysis: the model writes pandas code, with up to 2 fixes
        system = _RULES.format(today=datetime.now().strftime("%Y-%m-%d"), api=_api_doc(), context=_context())
        prompt = f"{system}\n\nRequest: {request}"
        for attempt in range(3):
            code = _extract_code(_llm.complete(prompt, max_tokens=1200))
            ok, output, charts = _run_code(code, name)
            if ok:
                break
            prompt = (f"{system}\n\nRequest: {request}\n\nYour previous script:\n```python\n{code}\n```\n"
                      f"It failed with:\n{output}\nFix it. Reply with ONLY the corrected code in one ```python block.")
        else:
            return f"I couldn't get the analysis to run after 3 tries. Last error:\n{output}\n(Script: {OUT / (name + '.py')})"
    # Show exactly what the script printed: no AI rewording of the numbers.
    printed = re.sub(r"^CHART: .+$\n?", "", output, flags=re.MULTILINE).strip()
    charts = list(dict.fromkeys(charts))
    for c in charts:
        subprocess.run(["open", c])
    tail = "".join(f"\nChart: {c}" for c in charts)
    return f"{printed}{tail}\n(Script: {OUT / (name + '.py')})"

def _tennis_accounts() -> str:
    code = ("import tp_data as t\n"
            "df = t.paper_accounts()\n"
            "for r in df.itertuples():\n"
            "    print(f'{r.account_id:<58} ${r.equity:>9,.2f}  ({r.profit:+,.2f})  fills {r.n_fills}, W/L {r.n_wins}/{r.n_losses}' + ('  HALTED' if r.halted else ''))\n"
            "print('as of', df['updated_utc'].max()[:16].replace('T', ' '), 'UTC')")
    ok, out, _ = _run_code(code, "_accounts")
    return f"Paper accounts (each started at $1,000):\n{out}" if ok else f"Couldn't read the paper ledger: {out}"

def briefing_facts() -> str:
    """A few exact lines about paper trading for the morning briefing ("" if the tennis tool is off or fails)."""
    if not _cfg.get("briefing", True) or not _root().exists():
        return ""
    try:
        ok, out, _ = _run_code("import tp_data as t\nt.briefing_summary()\n", "_briefing")
    except Exception:
        return ""
    return out.strip() if ok else ""

def _tennis_predict(player_a: str, player_b: str, surface: str = "Hard", best_of: int = 3) -> str:
    print("  (Loading the ATP history and model. This takes a few minutes.)", flush=True)
    script = _root() / "scripts" / "phase10h_v11_check.py"
    try:
        r = _run(["-B", str(script), "--player-a", player_a, "--player-b", player_b,
                  "--surface", str(surface).capitalize(), "--best-of", str(int(best_of)), "--json"], timeout=900, cwd=_root())
    except subprocess.TimeoutExpired:
        return "The model took longer than 15 minutes, so I stopped it."
    try:
        out = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        return f"The prediction script failed:\n{(r.stderr or r.stdout).strip()[-800:]}"
    if out.get("classification") != "V11_READY":
        return f"No prediction: {out.get('classification')}. Details: {json.dumps(out, default=str)[:600]}"
    keys = {k: v for k, v in out.items() if "prob" in k.lower() or "prematch" in k.lower() or "player" in k.lower()}
    raw = "\n".join(f"  {k}: {v}" for k, v in keys.items() if not isinstance(v, (dict, list)))
    return _llm.complete(
        f"Model output for {player_a} vs {player_b} ({surface}, best of {best_of}):\n{json.dumps(keys, default=str)[:2000]}\n"
        "State the pre-match win probability for each player as percentages in one or two sentences.",
        max_tokens=120,
    ).strip() + (f"\n\nModel output:\n{raw}" if raw else "")

# ── Planner shortcut: obvious tennis-data questions skip the model's routing (saves ~5-9s) ──

_TENNIS_WORDS = re.compile(
    r"\b(backtests?|backtested|paper[- ](?:trading|accounts?|bankroll|equity)|bankroll|p&l|pnl|drawdowns?|hit[- ]rate|"
    r"tennis strateg\w*|strateg(?:y|ies)\b.*\b(?:profit|made|make|perform\w*|results?|graph|chart|plot|compare|rank|best|worst))\b",
    re.IGNORECASE)
_PREDICT_WORDS = re.compile(r"\b(vs\.?|versus|who wins|who will win|predict\w*|odds of|chance)\b", re.IGNORECASE)

def _strategy_tokens() -> set[str]:
    """Short ids from the strategy list: X06, W05, APLUS, APV2, Y09, ... (needs the cached context)."""
    if not _context_cache:
        return set()
    ids = re.findall(r"^  (\S+)  \|", _context_cache, flags=re.MULTILINE)
    toks = {i.split("_")[0].lower() for i in ids} | {i.lower() for i in ids}
    return {t for t in toks if len(t) >= 3}   # skip 2-letter ids like B1/C2/N1 (too easy to collide)

def _is_tennis_data_question(text: str) -> bool:
    if _PREDICT_WORDS.search(text):
        return False   # "who wins X vs Y" -> let the planner extract players for tennis_predict
    if _TENNIS_WORDS.search(text):
        return True
    words = set(re.findall(r"[a-z0-9]+", text.lower().replace("a plus", "aplus").replace("a+", "aplus")))
    return bool(words & _strategy_tokens())

register("tennis_analyze",
    'Any question, backtest, comparison, or chart about tennis strategies, profit/P&L, paper accounts, model vs market, '
    'or match data. Needs: request (str: the user\'s full request in their words). '
    'Examples: "how much did X06 make last month, graph it" → {"action": "tennis_analyze", "request": "how much did X06 make last month, graph it"}, '
    '"compare the top 5 strategies by profit in a bar chart" → {"action": "tennis_analyze", "request": "compare the top 5 strategies by profit in a bar chart"}',
    _tennis_analyze, raw_input=True, shortcut=_is_tennis_data_question)
register("tennis_accounts",
    'Quick standings of the paper-trading accounts/bankroll. Example: "how are my paper accounts doing" → {"action": "tennis_accounts"}',
    _tennis_accounts)
register("tennis_predict",
    'Pre-match win probability from the tennis model. Needs: player_a (str), player_b (str). Optional: surface (Hard/Clay/Grass), '
    'best_of (3 or 5). Example: "who wins Sinner vs Alcaraz on clay" → {"action": "tennis_predict", "player_a": "Jannik Sinner", '
    '"player_b": "Carlos Alcaraz", "surface": "Clay"}',
    _tennis_predict)
