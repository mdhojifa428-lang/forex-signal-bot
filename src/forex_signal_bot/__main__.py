"""Run with: python -m forex_signal_bot"""
import argparse
import logging
import os
from decimal import Decimal
from datetime import datetime, timezone
from pathlib import Path

from .monitor import run_monitor
from .providers.yahoo_chart import fetch_candles
from .research import analyze_market, diagnose_candles
from .paper import daily_report, list_trades, performance_report
from .practice_lab import practice_report
from .nova_scalping import nova_campaign_report, NOVA_MAX_TRADES
from .gold_grid import (
    campaign_report as gold_grid_report,
    process_candle as process_gold_grid_candle,
    list_pending_notifications as list_gold_grid_notifications,
    mark_notification_sent as mark_gold_grid_notification_sent,
)
from .quality import QualityConfig, check_candles
from .strategy import SUPPORTED_TIMEFRAMES
from .symbols import DEFAULT_SYMBOLS
from .telegram import send_message, TelegramError


def _load_dotenv(path=".env"):
    try:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if not os.environ.get(key):
                    os.environ[key] = value
    except FileNotFoundError:
        pass


def _print_status(paper_db: str, telegram_configured: bool) -> None:
    Path(paper_db).parent.mkdir(parents=True, exist_ok=True)
    trades = list_trades(paper_db)
    statuses = {}
    for trade in trades:
        statuses[trade["status"]] = statuses.get(trade["status"], 0) + 1
    pending = sum(trade["notification_status"] == "PENDING" for trade in trades)
    print("Forex Signal Bot — local status")
    print(f"Telegram: {'configured' if telegram_configured else 'not configured'}")
    print(f"Total paper signals: {len(trades)}")
    print(f"Open paper trades: {statuses.get('OPEN', 0)}")
    print(f"TP3 completed: {statuses.get('TP3_COMPLETE', 0)}")
    print(f"Stopped: {statuses.get('STOPPED', 0)}")
    print(f"Time exits: {statuses.get('TIME_EXIT', 0)}")
    print(f"Pending notifications: {pending}")
    print("Trading mode: signal-only / paper journal; no broker orders")


def _print_daily_report(paper_db: str) -> None:
    Path(paper_db).parent.mkdir(parents=True, exist_ok=True)
    report = daily_report(paper_db)
    print(f"Paper report (Bangladesh time): {report['day']}")
    print(f"Signals: {report['total']}")
    print(f"Open: {report['open']}")
    print(f"TP1 reached: {report['tp1_reached']}")
    print(f"TP2 reached: {report['tp2_reached']}")
    print(f"TP3 completed: {report['tp3_complete']}")
    print(f"Stopped: {report['stopped']}")
    print(f"Time exits: {report['time_exits']}")
    print(f"Realized result: {report['realized_r']} R")
    print(f"Pending notifications: {report['pending_notifications']}")
    print("Research/paper results only; not live account profit or loss.")



def _print_performance_report(paper_db: str) -> None:
    Path(paper_db).parent.mkdir(parents=True, exist_ok=True)
    report = performance_report(paper_db)

    def show(label: str, stats: dict) -> None:
        rate = "N/A" if stats["win_rate_pct"] is None else f'{stats["win_rate_pct"]:.1f}%'
        average = "N/A" if stats["average_r"] is None else f'{stats["average_r"]:+.3f}R'
        factor = "N/A" if stats["profit_factor"] is None else (
            "infinite" if stats["profit_factor"].is_infinite() else f'{stats["profit_factor"]:.2f}'
        )
        print(f"{label}: closed={stats['closed']} | wins={stats['wins']} | "
              f"losses={stats['losses']} | breakeven={stats['breakeven']}")
        print(f"  Win rate: {rate} | Net: {stats['net_r']:+.3f}R | "
              f"Average: {average} | Profit factor: {factor}")
        print(f"  Maximum closed-trade drawdown: {stats['max_drawdown_r']:.3f}R")

    print("Paper performance — completed trades only")
    show("OVERALL", report["overall"])
    for symbol, stats in report["by_symbol"].items():
        show(symbol, stats)
    print(f"Still open: {report['open']}")
    print("Open trades are excluded from win rate and profit factor.")
    print("Research/paper journal only; not live account profit or loss.")

def _print_nova_report(nova_db: str) -> None:
    Path(nova_db).parent.mkdir(parents=True, exist_ok=True)
    report = nova_campaign_report(nova_db)
    print("NOVA sequential scalping — paper campaign")
    print(f"Entries: {report['total']}/{NOVA_MAX_TRADES}")
    print(f"Closed: {report['closed']} | Open: {report['open']}")
    print(f"WIN: {report['wins']} | LOSS: {report['losses']} | BREAKEVEN: {report['breakeven']}")
    print(f"Net result: {report['net_r']:+.3f}R")
    print(f"Campaign complete: {'YES' if report['complete'] else 'NO'}")
    print("Paper only; Yahoo GC=F Gold Futures data, not broker spot XAUUSD.")


def _print_practice_report(paper_db: str) -> None:
    report = practice_report(paper_db)
    print("AI-02 / AI-01 — 14-day Practice Strategy report")
    if not report["candidates"]:
        print("No Practice Strategy candidates yet.")
        return
    for item in report["candidates"]:
        print(f"{item['label']} | {item['symbol']} {item['timeframe']} | {item['status']}")
        win_rate = "N/A" if item["win_rate_pct"] is None else f"{item['win_rate_pct']:.1f}%"
        average = "N/A" if item["average_r"] is None else f"{item['average_r']:+.3f} R"
        factor = item["profit_factor"]
        factor_text = "N/A" if factor is None else (
            "infinite" if factor.is_infinite() else f"{factor:.2f}"
        )
        print(f"  Trades: {item['trades']} | Closed: {item['closed']} | "
              f"Open: {item['open']} | Wins: {item['wins']} | Losses: {item['losses']}")
        print(f"  Win rate: {win_rate} | Net: {item['net_r']:+.3f} R | "
              f"Average: {average} | Profit factor: {factor_text}")
        print(f"  Started: {item['created_at']} | Expires: {item['expires_at']}")
    print(f"Pending Practice Strategy alerts: {report['pending_alerts']}")
    print(f"Pending completion reports: {report['pending_reports']}")
    print("Experimental paper results only; no live orders or profitability guarantee.")


def _print_comparison_report(paper_db: str, nova_db: str) -> None:
    """Compare separate primary, NOVA, and AI-01 practice-paper journals."""
    primary = performance_report(paper_db)
    nova = nova_campaign_report(nova_db)
    practice = practice_report(paper_db)

    def rate(value):
        return "N/A" if value is None else f"{value:.1f}%"

    def factor(value):
        if value is None:
            return "N/A"
        return "infinite" if value.is_infinite() else f"{value:.2f}"

    overall = primary["overall"]
    print("STRATEGY COMPARISON — PAPER JOURNALS ONLY")
    print("AI-01 primary signal engine")
    print(f"  Closed: {overall['closed']} | Open: {primary['open']} | "
          f"W/L/BE: {overall['wins']}/{overall['losses']}/{overall['breakeven']}")
    average = "N/A" if overall["average_r"] is None else f"{overall['average_r']:+.3f}R"
    print(f"  Win rate: {rate(overall['win_rate_pct'])} | Net: {overall['net_r']:+.3f}R | "
          f"Average: {average} | "
          f"Profit factor: {factor(overall['profit_factor'])} | "
          f"Max drawdown: {overall['max_drawdown_r']:.3f}R")

    print("NOVA independent GOLD_FUTURES campaign")
    print(f"  Entries: {nova['total']}/{NOVA_MAX_TRADES} | "
          f"Closed: {nova['closed']} | Open: {nova['open']}")
    print(f"  W/L/BE: {nova['wins']}/{nova['losses']}/{nova['breakeven']} | "
          f"Net: {nova['net_r']:+.3f}R | Complete: {'YES' if nova['complete'] else 'NO'}")

    print("AI-02 proposed candidates / AI-01 forward Practice Strategy trials")
    if not practice["candidates"]:
        print("  No candidate trials recorded yet.")
    for item in practice["candidates"]:
        print(f"  {item['label']} | {item['symbol']} {item['timeframe']} | {item['status']}")
        average = "N/A" if item["average_r"] is None else f"{item['average_r']:+.3f}R"
        print(f"    Closed: {item['closed']} | Open: {item['open']} | "
              f"W/L: {item['wins']}/{item['losses']} | "
              f"Win rate: {rate(item['win_rate_pct'])} | Net: {item['net_r']:+.3f}R | "
              f"Average: {average} | "
              f"Profit factor: {factor(item['profit_factor'])}")
    print(f"Pending Practice alerts: {practice['pending_alerts']} | "
          f"Pending completion reports: {practice['pending_reports']}")
    print("These journals may cover different periods, symbols, and sample sizes; "
          "their results are not a controlled head-to-head test.")
    print("All results are experimental paper estimates, not live account P/L or a profitability claim.")


def _watchlist_from_env() -> tuple[str, ...]:
    raw = os.getenv("WATCHLIST_SYMBOLS", "").strip()
    if not raw:
        return DEFAULT_SYMBOLS
    symbols = tuple(dict.fromkeys(part.strip().upper() for part in raw.split(",") if part.strip()))
    if not symbols:
        raise ValueError("WATCHLIST_SYMBOLS must contain at least one supported symbol")
    unknown = sorted(set(symbols) - set(DEFAULT_SYMBOLS))
    if unknown:
        supported = ", ".join(DEFAULT_SYMBOLS)
        raise ValueError(f"Unsupported watchlist symbol(s): {', '.join(unknown)}. Supported: {supported}")
    return symbols


def _timeframe_from_env() -> str:
    timeframe = os.getenv("SIGNAL_TIMEFRAME", "5m").strip().lower()
    if timeframe not in SUPPORTED_TIMEFRAMES:
        supported = ", ".join(SUPPORTED_TIMEFRAMES)
        raise ValueError(f"SIGNAL_TIMEFRAME must be one of: {supported}")
    return timeframe


def main(argv=None):
    parser = argparse.ArgumentParser(description="Forex and Gold Futures signal monitor")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="scan the watchlist once and exit")
    mode.add_argument("--telegram-test", action="store_true",
                      help="send one Telegram test message without starting the market monitor")
    mode.add_argument("--report", action="store_true",
                      help="show today's Bangladesh-time paper-trade report without market requests")
    mode.add_argument("--performance", action="store_true",
                      help="show completed paper-trade performance overall and by symbol")
    mode.add_argument("--nova-performance", action="store_true",
                      help="show completed NOVA scalping paper-trade performance")
    mode.add_argument("--gold-grid-once", action="store_true",
                      help="process completed Gold Grid OHLC bars once in the separate paper campaign")
    mode.add_argument("--gold-grid-report", action="store_true",
                      help="show the Gold Grid 150-entry paper campaign report")
    mode.add_argument("--practice-report", action="store_true",
                      help="show AI-02 candidate strategies and 14-day AI-01 paper results")
    mode.add_argument("--comparison-report", action="store_true",
                      help="compare AI-01, NOVA, and AI-02/AI-01 Practice Strategy paper journals")
    mode.add_argument("--status", action="store_true",
                      help="show local paper-trading and notification status without market requests")
    mode.add_argument("--research", metavar="SYMBOL",
                      help="show data diagnostics and market regime context for one supported symbol")
    args = parser.parse_args(argv)

    _load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    poll_seconds = int(os.getenv("POLL_INTERVAL_SECONDS", "300"))
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    paper_db = os.getenv("PAPER_DB_PATH", "data/paper_trades.sqlite3")
    nova_paper_db = os.getenv("NOVA_PAPER_DB_PATH", "data/nova_150_campaign_v2.sqlite3")
    gold_grid_db = os.getenv("GOLD_GRID_DB_PATH", "data/gold_grid_paper.sqlite3")

    if args.telegram_test:
        if not token or not chat_id:
            raise SystemExit("Telegram test failed: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env")
        try:
            send_message(token, chat_id,
                         "FOREX SIGNAL BOT — Telegram connection test successful.\n"
                         "This was a test message; no market scan or broker order was run.")
        except TelegramError as exc:
            raise SystemExit(f"Telegram test failed: {exc}") from None
        print("Telegram test message sent successfully. Market monitor was not started.")
        return

    if args.research:
        timeframe = _timeframe_from_env()
        candles = fetch_candles(args.research, interval=timeframe)
        snapshot = analyze_market(candles)
        diagnostics = diagnose_candles(candles)
        print(f"Research snapshot: {args.research.upper()} ({timeframe})")
        print(f"Completed candles: {diagnostics.candle_count}")
        print(f"Median candle interval: {diagnostics.median_interval_seconds} seconds")
        print(f"Irregular intervals: {diagnostics.irregular_intervals}")
        print(f"Largest data gap: {diagnostics.largest_gap_seconds} seconds")
        print(f"Zero-range candles: {diagnostics.zero_range_candles}")
        print(f"Market regime: {snapshot.regime}")
        print(f"Momentum context: {snapshot.momentum}")
        print(f"RSI(14): {snapshot.rsi:.2f}")
        print(f"ATR: {snapshot.atr} ({snapshot.atr_percent:.4f}%)")
        print(f"Trend strength: {snapshot.trend_strength_atr:.2f} ATR")
        print("Context only; not a buy/sell signal or win probability.")
        return
    if args.status:
        _print_status(paper_db, bool(token and chat_id))
        grid = gold_grid_report(gold_grid_db)
        print(f"Gold Grid paper: entries={grid['entries']}/150 | open={grid['open']} | "
              f"W/L/BE={grid['wins']}/{grid['losses']}/{grid['breakeven']} | "
              f"net={grid['net_points']:+} points")
        return
    if args.report:
        _print_daily_report(paper_db)
        return
    if args.performance:
        _print_performance_report(paper_db)
        return
    if args.nova_performance:
        _print_nova_report(nova_paper_db)
        return
    if args.gold_grid_report:
        report = gold_grid_report(gold_grid_db)
        print("XAUUSD GOLD GRID SCALPER — PAPER CAMPAIGN")
        print(f"Entries: {report['entries']}/150 | Closed: {report['closed']} | Open: {report['open']}")
        print(f"WIN: {report['wins']} | LOSS: {report['losses']} | BREAKEVEN: {report['breakeven']}")
        print(f"Net result: {report['net_points']:+} broker points")
        print(f"Ambiguous OHLC bars skipped: {report['ambiguous_bars']}")
        print(f"Point size: {report['point_size']} | Fixed lot setting: {report['fixed_lot']}")
        print(f"Campaign complete: {'YES' if report['complete'] else 'NO'}")
        print("Yahoo GC=F Gold Futures OHLC proxy; not broker XAUUSD Bid/Ask.")
        print("Point-based paper result only; account-currency P/L is not estimated.")
        return
    if args.gold_grid_once:
        timeframe = _timeframe_from_env()
        candles = fetch_candles("GOLD_FUTURES", interval=timeframe)
        quality = check_candles(candles, config=QualityConfig(min_candles=1))
        if not quality.accepted:
            raise SystemExit("Gold Grid paper scan rejected: " + "; ".join(quality.reasons))
        max_age = 1800 if timeframe == "15m" else 900
        age = (datetime.now(timezone.utc) - candles[-1].opened_at.astimezone(timezone.utc)).total_seconds()
        if age < 0 or age > max_age:
            raise SystemExit(f"Gold Grid paper scan rejected: latest completed candle is stale ({int(age)} seconds)")
        try:
            point_size = Decimal(os.getenv("GOLD_GRID_POINT_SIZE", "0.01"))
        except Exception as exc:
            raise ValueError("GOLD_GRID_POINT_SIZE must be a positive decimal") from exc
        if not point_size.is_finite() or point_size <= 0:
            raise ValueError("GOLD_GRID_POINT_SIZE must be a positive finite decimal")
        opened = closed = ambiguous = 0
        for candle in candles:
            result = process_gold_grid_candle(gold_grid_db, candle, point_size=point_size)
            opened += result["opened"]
            closed += result["closed"]
            ambiguous += result["ambiguous"]
        for item in list_gold_grid_notifications(gold_grid_db):
            if token and chat_id:
                send_message(token, chat_id, item["message"])
            else:
                print(item["message"], flush=True)
            mark_gold_grid_notification_sent(gold_grid_db, item["id"])
        report = gold_grid_report(gold_grid_db)
        print("XAUUSD GOLD GRID SCALPER — PAPER SCAN")
        print(f"Completed candles processed: {len(candles)} ({timeframe})")
        print(f"New entries: {opened} | Newly closed: {closed} | Ambiguous bars skipped: {ambiguous}")
        print(f"Campaign: {report['entries']}/150 entries | W/L/BE: {report['wins']}/{report['losses']}/{report['breakeven']}")
        print(f"Net result: {report['net_points']:+} broker points | Open: {report['open']}")
        print("Yahoo GC=F Gold Futures OHLC proxy; no broker orders; account-currency P/L not estimated.")
        return
    if args.practice_report:
        _print_practice_report(paper_db)
        return
    if args.comparison_report:
        _print_comparison_report(paper_db, nova_paper_db)
        return

    try:
        max_daily_loss_r = Decimal(os.getenv("MAX_DAILY_LOSS_R", "3.0"))
        max_concurrent_signals = int(os.getenv("MAX_CONCURRENT_SIGNALS", "3"))
        max_holding_bars = int(os.getenv("MAX_HOLDING_BARS", "48"))
        gold_grid_point_size = Decimal(os.getenv("GOLD_GRID_POINT_SIZE", "0.01"))
    except Exception as exc:
        raise ValueError("MAX_DAILY_LOSS_R, MAX_CONCURRENT_SIGNALS, MAX_HOLDING_BARS, and GOLD_GRID_POINT_SIZE must be valid numbers") from exc
    if not gold_grid_point_size.is_finite() or gold_grid_point_size <= 0:
        raise ValueError("GOLD_GRID_POINT_SIZE must be a positive finite decimal")

    run_monitor(
        poll_seconds=poll_seconds,
        telegram_token=token,
        telegram_chat_id=chat_id,
        paper_db_path=paper_db,
        symbols=_watchlist_from_env(),
        once=args.once,
        timeframe=_timeframe_from_env(),
        max_daily_loss_r=max_daily_loss_r,
        max_concurrent_signals=max_concurrent_signals,
        daily_report_time=os.getenv("DAILY_REPORT_TIME", "21:00"),
        max_holding_bars=max_holding_bars,
        nova_paper_db_path=nova_paper_db,
        gold_grid_db_path=gold_grid_db,
        gold_grid_point_size=gold_grid_point_size,
    )


if __name__ == "__main__":
    main()
