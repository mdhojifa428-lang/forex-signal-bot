from forex_signal_bot import __main__ as cli


def test_status_command_reports_local_state_without_market_scan(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "state" / "paper.sqlite"
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("PAPER_DB_PATH", str(db_path))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(
        cli, "run_monitor",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("market scan should not run")),
    )

    cli.main(["--status"])

    output = capsys.readouterr().out
    assert "Telegram: not configured" in output
    assert "Total paper signals: 0" in output
    assert "Pending notifications: 0" in output
    assert "no broker orders" in output


def test_report_command_creates_new_database_directory_without_market_scan(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "new-state" / "nested" / "paper.sqlite"
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("PAPER_DB_PATH", str(db_path))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(
        cli, "run_monitor",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("market scan should not run")),
    )

    cli.main(["--report"])

    output = capsys.readouterr().out
    assert "Paper report (Bangladesh time):" in output
    assert "Signals: 0" in output
    assert "Research/paper results only" in output
    assert db_path.exists()


def test_watchlist_env_selects_supported_symbols_and_removes_duplicates(monkeypatch):
    monkeypatch.setenv("WATCHLIST_SYMBOLS", " eurusd, USDJPY,eurusd ")
    assert cli._watchlist_from_env() == ("EURUSD", "USDJPY")


def test_watchlist_env_defaults_to_full_watchlist(monkeypatch):
    monkeypatch.delenv("WATCHLIST_SYMBOLS", raising=False)
    from forex_signal_bot.symbols import DEFAULT_SYMBOLS
    assert cli._watchlist_from_env() == DEFAULT_SYMBOLS


def test_watchlist_env_rejects_unknown_symbols(monkeypatch):
    monkeypatch.setenv("WATCHLIST_SYMBOLS", "EURUSD, BTCUSD")
    import pytest
    with pytest.raises(ValueError, match="BTCUSD"):
        cli._watchlist_from_env()




def test_load_dotenv_overrides_empty_environment_variables(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TELEGRAM_BOT_TOKEN=test-token\nTELEGRAM_CHAT_ID=123456\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")

    cli._load_dotenv(env_file)

    assert cli.os.environ["TELEGRAM_BOT_TOKEN"] == "test-token"
    assert cli.os.environ["TELEGRAM_CHAT_ID"] == "123456"


def test_load_dotenv_preserves_nonempty_environment_variables(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TELEGRAM_BOT_TOKEN=file-token\nTELEGRAM_CHAT_ID=123456\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "existing-token")

    cli._load_dotenv(env_file)

    assert cli.os.environ["TELEGRAM_BOT_TOKEN"] == "existing-token"
    assert cli.os.environ["TELEGRAM_CHAT_ID"] == "123456"


def test_research_command_prints_market_context_without_starting_monitor(monkeypatch, capsys):
    from decimal import Decimal as D
    from datetime import datetime, timezone
    from forex_signal_bot.quality import Candle
    from forex_signal_bot.research import MarketSnapshot, DataDiagnostics

    rows = [Candle(datetime(2026, 1, 1, tzinfo=timezone.utc), D("1.1"),
                   D("1.2"), D("1.0"), D("1.1"))] * 60
    snapshot = MarketSnapshot("RANGE", "NEUTRAL", D("1.1"), D("1.1"),
                              D("0.01"), D("0.9"), D("50"), D("0"),
                              ("EMA separation: 0.00 ATR",))
    diagnostics = DataDiagnostics(60, 300, 0, 300, 0)
    calls = {}
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("SIGNAL_TIMEFRAME", "15m")
    monkeypatch.setattr(cli, "fetch_candles",
                        lambda symbol, **kwargs: (calls.update(symbol=symbol, **kwargs) or rows))
    monkeypatch.setattr(cli, "analyze_market", lambda candles: snapshot)
    monkeypatch.setattr(cli, "diagnose_candles", lambda candles: diagnostics)
    monkeypatch.setattr(cli, "run_monitor",
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError("monitor should not run")))

    cli.main(["--research", "EURUSD"])

    output = capsys.readouterr().out
    assert "Research snapshot: EURUSD (15m)" in output
    assert "Market regime: RANGE" in output
    assert "Momentum context: NEUTRAL" in output
    assert "not a buy/sell signal" in output
    assert calls == {"symbol": "EURUSD", "interval": "15m"}


def test_timeframe_env_defaults_to_five_minutes(monkeypatch):
    monkeypatch.delenv("SIGNAL_TIMEFRAME", raising=False)
    assert cli._timeframe_from_env() == "5m"


def test_timeframe_env_accepts_fifteen_minutes(monkeypatch):
    monkeypatch.setenv("SIGNAL_TIMEFRAME", "15M")
    assert cli._timeframe_from_env() == "15m"


def test_timeframe_env_rejects_unsupported_value(monkeypatch):
    import pytest
    monkeypatch.setenv("SIGNAL_TIMEFRAME", "1h")
    with pytest.raises(ValueError, match="SIGNAL_TIMEFRAME"):
        cli._timeframe_from_env()



def test_performance_command_prints_empty_report_without_market_scan(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "performance.sqlite"
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("PAPER_DB_PATH", str(db_path))
    monkeypatch.setattr(cli, "run_monitor",
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError("market scan should not run")))

    cli.main(["--performance"])

    output = capsys.readouterr().out
    assert "Paper performance" in output
    assert "OVERALL: closed=0" in output
    assert "Still open: 0" in output
    assert "not live account profit or loss" in output


def test_practice_report_command_shows_empty_lab_without_market_scan(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "practice.sqlite"
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("PAPER_DB_PATH", str(db_path))
    monkeypatch.setattr(
        cli, "run_monitor",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("market scan should not run")),
    )

    cli.main(["--practice-report"])

    output = capsys.readouterr().out
    assert "AI-02 / AI-01" in output
    assert "No Practice Strategy candidates yet." in output



def test_comparison_report_compares_all_paper_journals_without_market_scan(tmp_path, monkeypatch, capsys):
    paper_db = tmp_path / "paper.sqlite"
    nova_db = tmp_path / "nova.sqlite"
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("PAPER_DB_PATH", str(paper_db))
    monkeypatch.setenv("NOVA_PAPER_DB_PATH", str(nova_db))
    monkeypatch.setattr(
        cli, "run_monitor",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("market scan should not run")),
    )

    cli.main(["--comparison-report"])

    output = capsys.readouterr().out
    assert "STRATEGY COMPARISON" in output
    assert "AI-01 primary signal engine" in output
    assert "NOVA independent GOLD_FUTURES campaign" in output
    assert "AI-02 proposed candidates" in output
    assert "No candidate trials recorded yet." in output
    assert "not a controlled head-to-head test" in output
    assert paper_db.exists()
    assert nova_db.exists()



def test_monitor_defaults_to_fresh_nova_campaign_database(tmp_path, monkeypatch):
    calls = {}
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.delenv("NOVA_PAPER_DB_PATH", raising=False)
    monkeypatch.setenv("PAPER_DB_PATH", str(tmp_path / "paper.sqlite"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(cli, "run_monitor", lambda **kwargs: calls.update(kwargs))

    cli.main([])

    assert calls["nova_paper_db_path"] == "data/nova_150_campaign_v2.sqlite3"


def test_explicit_nova_database_path_still_overrides_fresh_default(tmp_path, monkeypatch):
    calls = {}
    custom_path = str(tmp_path / "custom-nova.sqlite")
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("NOVA_PAPER_DB_PATH", custom_path)
    monkeypatch.setenv("PAPER_DB_PATH", str(tmp_path / "paper.sqlite"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(cli, "run_monitor", lambda **kwargs: calls.update(kwargs))

    cli.main([])

    assert calls["nova_paper_db_path"] == custom_path
