"""
Backtest: M15 EMA bias + M5 ORB (US500 / SPX500 OANDA CFD)
Author: Vicente + GPT helper
License: MIT

Uso (CSV, recomendado):
  python orb_m15_oanda_backtest.py --source csv --csv-path data_oanda_US500_M1.csv \
    --start 2024-01-01 --end 2024-06-30

Uso (API OANDA; requiere oandapyV20):
  python orb_m15_oanda_backtest.py --source api --instrument US500_USD \
    --start 2024-01-01 --end 2024-06-30 --token TU_TOKEN --practice
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from typing import Optional, Tuple, List
import sys
import math
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

try:
    # Python 3.9+
    from zoneinfo import ZoneInfo  # noqa
except Exception:
    from pytz import timezone as ZoneInfo  # noqa

# ---------------------- OANDA OPTIONAL IMPORTS ----------------------
OANDA_AVAILABLE = False
try:
    import oandapyV20
    from oandapyV20 import API as OANDA_API
    from oandapyV20.endpoints.instruments import InstrumentsCandles

    OANDA_AVAILABLE = True
except Exception:
    pass


# ---------------------- HELPERS ----------------------
def parse_dt_utc(s: str) -> pd.Timestamp:
    ts = pd.Timestamp(s)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def ensure_tz_aware_utc(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    if idx.tz is None:
        return idx.tz_localize("UTC")
    return idx.tz_convert("UTC")


def to_ny(ts: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return ts.tz_convert("America/New_York")


# ---------------------- DATA LOADERS ----------------------
def load_csv_m1(path: str) -> pd.DataFrame:
    """
    CSV esperado (case-insensitive):
      time, open, high, low, close, [volume]
    'time' puede venir naive/UTC; se convierte a UTC tz-aware.
    """
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    req = ["time", "open", "high", "low", "close"]
    for r in req:
        if r not in cols:
            raise ValueError(f"CSV missing required column: {r}")

    # Normalizamos nombres
    rename_map = {
        cols["time"]: "time",
        cols["open"]: "open",
        cols["high"]: "high",
        cols["low"]: "low",
        cols["close"]: "close",
    }
    if "volume" in cols:
        rename_map[cols["volume"]] = "volume"
    df = df.rename(columns=rename_map)

    df["time"] = pd.to_datetime(df["time"], utc=True)
    if "volume" not in df.columns:
        df["volume"] = np.nan

    df = df[["time", "open", "high", "low", "close", "volume"]].sort_values("time")
    df = df.set_index("time")
    df.index = ensure_tz_aware_utc(df.index)
    return df


def fetch_oanda_m1(
    instrument: str,
    start: str,
    end: str,
    token: str,
    practice: bool = True,
    price: str = "M",
) -> pd.DataFrame:
    """
    Descarga velas M1 desde OANDA v20 (si está instalada oandapyV20).
    price: 'M' (mid), 'B' (bid), 'A' (ask)
    """
    if not OANDA_AVAILABLE:
        raise RuntimeError(
            "oandapyV20 no está instalada. Use CSV o 'pip install oandapyV20'."
        )

    start_ts = parse_dt_utc(start)
    end_ts = parse_dt_utc(end)
    env = "practice" if practice else "live"
    client = OANDA_API(access_token=token, environment=env)

    all_rows: List[Tuple[pd.Timestamp, float, float, float, float, int]] = []
    cur_from = start_ts
    granularity = "M1"
    while cur_from < end_ts:
        cur_to = min(cur_from + timedelta(days=5), end_ts)  # 5 días por chunk
        params = {
            "from": cur_from.isoformat(),
            "to": cur_to.isoformat(),
            "granularity": granularity,
            "price": price,
        }
        r = client.request(InstrumentsCandles(instrument=instrument, params=params))
        candles = r.get("candles", [])
        for c in candles:
            if not c.get("complete", False):
                continue
            t = pd.to_datetime(c["time"])
            t = t.tz_convert("UTC") if t.tzinfo else t.tz_localize("UTC")
            p = c["mid"] if price == "M" else c["bid"] if price == "B" else c["ask"]
            o = float(p["o"])
            h = float(p["h"])
            l = float(p["l"])
            cl = float(p["c"])
            v = int(c.get("volume", 0))
            all_rows.append((t, o, h, l, cl, v))
        cur_from = cur_to

    if not all_rows:
        raise RuntimeError("No candles returned. Verifique instrumento y rango.")
    df = pd.DataFrame(
        all_rows, columns=["time", "open", "high", "low", "close", "volume"]
    ).set_index("time")
    df = df.sort_index()
    return df


# ---------------------- CORE BACKTEST ----------------------
@dataclass
class BTConfig:
    orb_minutes: int = 5
    ema_fast: int = 50  # en M15
    ema_slow: int = 200  # en M15
    require_price_vs_fast: bool = True
    session_tz: str = "America/New_York"
    session_start: str = "09:30"
    session_end: str = "16:00"
    one_trade_per_session: bool = True
    sl_mult: float = 1.0
    tp_mult: float = 1.5
    both_hit_tp_wins: bool = True
    use_rvol: bool = False
    rvol_lookback: int = 10
    rvol_threshold: float = 1.5
    min_rvol_sessions: int = 5  # historial mínimo antes de aplicar RVOL
    entry_mode: str = (
        "stop"  # 'stop' (al tocar OR) o 'close' (al cierre después de cruzar)
    )
    spread_pts: float = 0.0  # coste por lado en puntos
    slippage_pts: float = 0.0  # deslizamiento extra de entrada


@dataclass
class Trade:
    date: pd.Timestamp
    direction: int  # 1 long, -1 short
    entry_time: pd.Timestamp
    entry_price: float
    exit_time: pd.Timestamp
    exit_price: float
    result: str  # 'TP','SL','EOD'
    orh: float
    orl: float
    or_range: float
    tp: float
    sl: float
    r_mult: float
    rvol: Optional[float]


def build_sessions_mask(m1: pd.DataFrame, cfg: BTConfig) -> pd.Series:
    ny = to_ny(m1.index)
    local = pd.DataFrame(index=m1.index)
    local["date"] = ny.date
    ss = (
        pd.to_datetime(local["date"].astype(str) + " " + cfg.session_start)
        .dt.tz_localize(cfg.session_tz)
        .tz_convert("UTC")
    )
    se = (
        pd.to_datetime(local["date"].astype(str) + " " + cfg.session_end)
        .dt.tz_localize(cfg.session_tz)
        .tz_convert("UTC")
    )
    in_sess = (m1.index >= ss) & (m1.index < se)
    return in_sess


def compute_or_levels(
    m1: pd.DataFrame, in_sess: pd.Series, cfg: BTConfig
) -> pd.DataFrame:
    """Calcula ORH/ORL con M1 para los primeros N minutos tras la apertura (por día)."""
    tz = cfg.session_tz
    m1c = m1.copy()
    ny = to_ny(m1c.index)
    m1c["date_local"] = ny.date
    m1c["in_sess"] = in_sess.values

    orh, orl, or_end_ts = [], [], []
    grouped = m1c[m1c["in_sess"]].groupby("date_local", sort=True)
    for d, g in grouped:
        open_local = pd.Timestamp(f"{d} {cfg.session_start}", tz=tz).tz_convert("UTC")
        or_end = open_local + timedelta(minutes=cfg.orb_minutes)
        win = g[(g.index >= open_local) & (g.index < or_end)]
        if win.empty:
            orh.append(np.nan)
            orl.append(np.nan)
            or_end_ts.append(pd.NaT)
            continue
        orh.append(win["high"].max())
        orl.append(win["low"].min())
        or_end_ts.append(or_end)

    or_df = pd.DataFrame(
        {
            "date_local": [d for d, _ in grouped],
            "ORH": orh,
            "ORL": orl,
            "OR_end_utc": or_end_ts,
        }
    ).set_index("date_local")

    out = m1c[["date_local"]].copy()
    out["ORH"] = out["date_local"].map(or_df["ORH"])
    out["ORL"] = out["date_local"].map(or_df["ORL"])
    out["OR_end_utc"] = out["date_local"].map(or_df["OR_end_utc"])
    return out[["ORH", "ORL", "OR_end_utc", "date_local"]]


def resample_ohlc(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    o = df["open"].resample(rule).first()
    h = df["high"].resample(rule).max()
    l = df["low"].resample(rule).min()
    c = df["close"].resample(rule).last()
    v = df["volume"].resample(rule).sum(min_count=1)
    out = pd.DataFrame(
        {"open": o, "high": h, "low": l, "close": c, "volume": v}
    ).dropna(subset=["open", "high", "low", "close"], how="any")
    return out


def compute_bias_m15(m1: pd.DataFrame, cfg: BTConfig) -> pd.DataFrame:
    m15 = resample_ohlc(m1, "15min")
    m15["ema_fast"] = ema(m15["close"], cfg.ema_fast)
    m15["ema_slow"] = ema(m15["close"], cfg.ema_slow)
    m15["long_bias"] = (m15["ema_fast"] > m15["ema_slow"]).astype(int)
    m15["short_bias"] = (m15["ema_fast"] < m15["ema_slow"]).astype(int)
    return m15[["ema_fast", "ema_slow", "long_bias", "short_bias"]]


def merge_bias_to_m5(
    m5: pd.DataFrame, m15_bias: pd.DataFrame, cfg: BTConfig
) -> pd.DataFrame:
    merged = pd.merge_asof(
        m5.sort_index(),
        m15_bias.sort_index(),
        left_index=True,
        right_index=True,
        direction="backward",
    )
    if cfg.require_price_vs_fast:
        merged["long_bias"] = np.where(
            (merged["ema_fast"].notna()) & (m5["close"] > merged["ema_fast"]),
            merged["long_bias"],
            0,
        )
        merged["short_bias"] = np.where(
            (merged["ema_fast"].notna()) & (m5["close"] < merged["ema_fast"]),
            merged["short_bias"],
            0,
        )
    return merged


def compute_rvol_hist(m1: pd.DataFrame, in_sess: pd.Series, cfg: BTConfig) -> pd.Series:
    """RVOL: volumen del ORB vs promedio de N sesiones previas (shifted)."""
    tz = cfg.session_tz
    ny = to_ny(m1.index)
    df = m1.copy()
    df["date_local"] = ny.date
    df["in_sess"] = in_sess.values
    recs = []
    for d, g in df[df["in_sess"]].groupby("date_local", sort=True):
        open_local = pd.Timestamp(f"{d} {cfg.session_start}", tz=tz).tz_convert("UTC")
        or_end = open_local + timedelta(minutes=cfg.orb_minutes)
        win = g[(g.index >= open_local) & (g.index < or_end)]
        orb_vol = float(win["volume"].sum()) if "volume" in win else np.nan
        recs.append((d, orb_vol))
    hist = (
        pd.DataFrame(recs, columns=["date_local", "orb_vol"])
        .set_index("date_local")
        .sort_index()
    )
    hist["avg_prev"] = (
        hist["orb_vol"].rolling(cfg.rvol_lookback, min_periods=1).mean().shift(1)
    )
    hist["rvol"] = hist["orb_vol"] / hist["avg_prev"]
    return hist["rvol"]


def backtest(m1: pd.DataFrame, cfg: BTConfig) -> Tuple[pd.DataFrame, pd.DataFrame]:
    # Máscaras y niveles OR
    in_sess = build_sessions_mask(m1, cfg)
    or_cols = compute_or_levels(m1, in_sess, cfg)  # M1 indexado

    # M5
    m5 = resample_ohlc(m1, "5min")
    m5["date_local"] = to_ny(m5.index).date

    # OR por día
    or_daily = or_cols.drop_duplicates("date_local").set_index("date_local")
    m5 = m5.join(or_daily, on="date_local")

    # Sesgo M15
    m15_bias = compute_bias_m15(m1, cfg)
    m5 = m5.join(
        merge_bias_to_m5(m5, m15_bias, cfg)[
            ["ema_fast", "ema_slow", "long_bias", "short_bias"]
        ]
    )

    # RVOL por día (opcional)
    if cfg.use_rvol:
        rvol_daily = compute_rvol_hist(m1, in_sess, cfg)
        m5 = m5.join(rvol_daily.rename("rvol"), on="date_local")
    else:
        m5["rvol"] = np.nan

    # Señales post OR (usamos toque de high/low coherente con entry_mode='stop')
    m5["or_range"] = m5["ORH"] - m5["ORL"]
    m5["after_or"] = m5.index >= m5["OR_end_utc"]
    m5["long_signal"] = (
        (m5["after_or"])
        & (m5["long_bias"] == 1)
        & (m5["high"] >= m5["ORH"])
        & (m5["high"].shift(1) < m5["ORH"])
    )
    m5["short_signal"] = (
        (m5["after_or"])
        & (m5["short_bias"] == 1)
        & (m5["low"] <= m5["ORL"])
        & (m5["low"].shift(1) > m5["ORL"])
    )

    # Filtro RVOL y warm-up
    if cfg.use_rvol:
        # Contamos sesiones previas disponibles por día:
        day_order = pd.Series(
            range(len(m5.groupby("date_local"))),
            index=[d for d, _ in m5.groupby("date_local")],
        )
        m5["day_idx"] = m5["date_local"].map(day_order)
        warm_ok = m5["day_idx"] >= cfg.min_rvol_sessions
        m5["rvol_ok"] = (m5["rvol"] >= cfg.rvol_threshold) & warm_ok
        m5["long_signal"] &= m5["rvol_ok"]
        m5["short_signal"] &= m5["rvol_ok"]
    else:
        m5["rvol_ok"] = True

    # Simulación: máximo 1 trade por sesión
    trades: List[Trade] = []
    for d, g in m5.groupby("date_local", sort=True):
        g = g.dropna(subset=["ORH", "ORL", "or_range", "OR_end_utc"], how="any")
        if g.empty:
            continue
        g = g[g["after_or"]]
        if g.empty:
            continue

        entry_row = None
        if cfg.one_trade_per_session:
            idx_sig = g.index[g["long_signal"] | g["short_signal"]]
            if len(idx_sig) == 0:
                continue
            entry_row = g.loc[idx_sig[0]]
        else:
            idx_sig = g.index[g["long_signal"] | g["short_signal"]]
            if len(idx_sig) == 0:
                continue
            entry_row = g.loc[idx_sig[0]]

        direction = 1 if bool(entry_row["long_signal"]) else -1
        orh = float(entry_row["ORH"])
        orl = float(entry_row["ORL"])
        rng = float(entry_row["or_range"])
        if rng <= 0 or math.isnan(rng):
            continue

        # Precio de entrada
        if cfg.entry_mode == "stop":
            entry_price = orh if direction == 1 else orl
        else:  # 'close'
            entry_price = float(entry_row["close"])

        entry_price += (
            (cfg.slippage_pts + cfg.spread_pts)
            if direction == 1
            else -(cfg.slippage_pts + cfg.spread_pts)
        )

        tp = entry_price + cfg.tp_mult * rng * direction
        sl = entry_price - cfg.sl_mult * rng * direction

        # Recorrido posterior hasta fin de sesión
        post = g.loc[entry_row.name :]
        exit_price = entry_price
        exit_time = entry_row.name
        result = "EOD"
        for ts, row in post.iterrows():
            hi = float(row["high"])
            lo = float(row["low"])
            hit_tp = (hi >= tp) if direction == 1 else (lo <= tp)
            hit_sl = (lo <= sl) if direction == 1 else (hi >= sl)
            if hit_tp and hit_sl:
                if cfg.both_hit_tp_wins:
                    exit_price = tp
                    result = "TP"
                    exit_time = ts
                else:
                    exit_price = sl
                    result = "SL"
                    exit_time = ts
                break
            elif hit_tp:
                exit_price = tp
                result = "TP"
                exit_time = ts
                break
            elif hit_sl:
                exit_price = sl
                result = "SL"
                exit_time = ts
                break
            else:
                exit_time = ts
                exit_price = float(row["close"])

        # Coste de salida (spread simétrico)
        exit_price -= cfg.spread_pts if direction == 1 else -cfg.spread_pts

        r_mult = (exit_price - entry_price) / (rng * direction) if rng != 0 else np.nan
        trades.append(
            Trade(
                date=pd.Timestamp(d).tz_localize(cfg.session_tz).tz_convert("UTC"),
                direction=direction,
                entry_time=entry_row.name,
                entry_price=float(entry_price),
                exit_time=exit_time,
                exit_price=float(exit_price),
                result=result,
                orh=orh,
                orl=orl,
                or_range=rng,
                tp=float(tp),
                sl=float(sl),
                r_mult=float(r_mult),
                rvol=(
                    float(entry_row["rvol"])
                    if "rvol" in entry_row and not pd.isna(entry_row["rvol"])
                    else None
                ),
            )
        )

    trades_df = pd.DataFrame([t.__dict__ for t in trades])
    if trades_df.empty:
        summary = pd.DataFrame({"metric": ["trades"], "value": [0]})
        return trades_df, summary

    # Métricas
    wins = trades_df[trades_df["result"] == "TP"]
    losses = trades_df[trades_df["result"] == "SL"]
    none = trades_df[trades_df["result"] == "EOD"]
    win_rate = len(wins) / len(trades_df) if len(trades_df) > 0 else np.nan
    pf = (
        (wins["r_mult"].clip(lower=0).sum()) / (losses["r_mult"].abs().sum() + 1e-9)
        if len(losses) > 0
        else np.nan
    )
    expectancy = trades_df["r_mult"].mean()
    avg_win = wins["r_mult"].mean() if len(wins) > 0 else np.nan
    avg_loss = losses["r_mult"].mean() if len(losses) > 0 else np.nan

    trades_df = trades_df.sort_values("entry_time")
    trades_df["cum_R"] = trades_df["r_mult"].cumsum()
    roll_max = trades_df["cum_R"].cummax()
    drawdown = trades_df["cum_R"] - roll_max
    max_dd = drawdown.min()

    summary = pd.DataFrame(
        {
            "metric": [
                "trades",
                "win_rate",
                "profit_factor",
                "expectancy_R",
                "avg_win_R",
                "avg_loss_R",
                "maxDD_R",
            ],
            "value": [
                len(trades_df),
                win_rate,
                pf,
                expectancy,
                avg_win,
                avg_loss,
                max_dd,
            ],
        }
    )
    return trades_df, summary


# ---------------------- MAIN ----------------------
def main():
    ap = argparse.ArgumentParser(description="Backtest: M15 EMA bias + M5 ORB (OANDA)")
    ap.add_argument("--source", choices=["csv", "api"], default="csv")
    ap.add_argument("--csv-path", type=str, help="Ruta a CSV con M1 OHLCV")
    ap.add_argument(
        "--instrument",
        type=str,
        default="US500_USD",
        help="OANDA instrument (p.ej., US500_USD o SPX500_USD)",
    )
    ap.add_argument("--start", type=str, required=True, help="Inicio (YYYY-MM-DD) UTC")
    ap.add_argument("--end", type=str, required=True, help="Fin (YYYY-MM-DD) UTC")
    ap.add_argument("--token", type=str, default=None, help="Token OANDA si source=api")
    ap.add_argument(
        "--practice", action="store_true", help="Usar entorno practice (default)"
    )

    # Parámetros
    ap.add_argument("--orb", type=int, default=5, help="Minutos del ORB")
    ap.add_argument("--ema-fast", type=int, default=50)
    ap.add_argument("--ema-slow", type=int, default=200)
    ap.add_argument("--require-price-vs-fast", action="store_true")
    ap.add_argument(
        "--no-require-price-vs-fast", dest="require_price_vs_fast", action="store_false"
    )
    ap.set_defaults(require_price_vs_fast=True)
    ap.add_argument("--sl-mult", type=float, default=1.0)
    ap.add_argument("--tp-mult", type=float, default=1.5)
    ap.add_argument("--both-hit-tp-wins", action="store_true")
    ap.set_defaults(both_hit_tp_wins=True)
    ap.add_argument("--entry-mode", choices=["stop", "close"], default="stop")
    ap.add_argument("--spread-pts", type=float, default=0.0)
    ap.add_argument("--slippage-pts", type=float, default=0.0)

    # RVOL (opcional)
    ap.add_argument("--use-rvol", action="store_true")
    ap.add_argument("--rvol-lookback", type=int, default=10)
    ap.add_argument("--rvol-threshold", type=float, default=1.5)
    ap.add_argument("--min-rvol-sessions", type=int, default=5)

    # Salidas
    ap.add_argument("--out-trades", type=str, default="trades_orb_m15.csv")
    ap.add_argument("--out-summary", type=str, default="summary_orb_m15.csv")
    args = ap.parse_args()

    cfg = BTConfig(
        orb_minutes=args.orb,
        ema_fast=args.ema_fast,
        ema_slow=args.ema_slow,
        require_price_vs_fast=args.require_price_vs_fast,
        sl_mult=args.sl_mult,
        tp_mult=args.tp_mult,
        both_hit_tp_wins=args.both_hit_tp_wins,
        use_rvol=args.use_rvol,
        rvol_lookback=args.rvol_lookback,
        rvol_threshold=args.rvol_threshold,
        min_rvol_sessions=args.min_rvol_sessions,
        entry_mode=args.entry_mode,
        spread_pts=args.spread_pts,
        slippage_pts=args.slippage_pts,
    )

    # Carga de datos
    if args.source == "csv":
        if not args.csv_path:
            print("Proporcione --csv-path para modo CSV.", file=sys.stderr)
            sys.exit(2)
        m1 = load_csv_m1(args.csv_path)
        m1 = m1[
            (m1.index >= parse_dt_utc(args.start)) & (m1.index < parse_dt_utc(args.end))
        ]
    else:
        if not OANDA_AVAILABLE:
            print(
                "oandapyV20 no instalada. Use CSV o 'pip install oandapyV20'.",
                file=sys.stderr,
            )
            sys.exit(2)
        if not args.token:
            print("Proporcione --token para modo API.", file=sys.stderr)
            sys.exit(2)
        m1 = fetch_oanda_m1(
            args.instrument, args.start, args.end, args.token, practice=args.practice
        )

    if m1.empty:
        print("No hay datos para el rango dado.", file=sys.stderr)
        sys.exit(1)

    trades_df, summary_df = backtest(m1, cfg)
    trades_df.to_csv(args.out_trades, index=False)
    summary_df.to_csv(args.out_summary, index=False)

    print("\n=== SUMMARY ===")
    print(summary_df.to_string(index=False))
    print("\n=== FIRST 5 TRADES ===")
    print(trades_df.head().to_string(index=False))
    print(f"\nSaved trades to: {args.out_trades}")
    print(f"Saved summary to: {args.out_summary}")


if __name__ == "__main__":
    main()
