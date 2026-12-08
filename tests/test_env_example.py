from forex_signal_bot import __main__ as cli


def test_env_example_documents_supported_signal_timeframe():
    from pathlib import Path

    env_example = Path(__file__).resolve().parents[1] / ".env.example"
    content = env_example.read_text(encoding="utf-8")
    assert "SIGNAL_TIMEFRAME=5m" in content



def test_env_example_documents_paper_time_exit():
    from pathlib import Path

    env_example = Path(__file__).resolve().parents[1] / ".env.example"
    content = env_example.read_text(encoding="utf-8")
    assert "MAX_HOLDING_BARS=48" in content
