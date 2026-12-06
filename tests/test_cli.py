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
    assert "Signals: 0" in output
    assert "Research/paper results only" in output
    assert db_path.exists()
