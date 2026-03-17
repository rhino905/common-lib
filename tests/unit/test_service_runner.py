import signal

import pytest

from common import service_runner


def test_run_async_service_handles_keyboard_interrupt(monkeypatch, caplog):
    executed = {}

    async def factory():
        executed["ran"] = True
        raise KeyboardInterrupt()

    monkeypatch.setattr(service_runner, "setup_logging", lambda name: None)
    monkeypatch.setattr(service_runner, "ensure_single_instance_sync", lambda name: None)

    with caplog.at_level("INFO"):
        service_runner.run_async_service(factory, service_name="test_service")

    assert executed.get("ran") is True
    assert any("interrupted by user" in record.message for record in caplog.records)


def test_run_async_service_propagates_other_exceptions(monkeypatch):
    async def factory():
        raise RuntimeError("boom")

    monkeypatch.setattr(service_runner, "setup_logging", lambda name: None)
    monkeypatch.setattr(service_runner, "ensure_single_instance_sync", lambda name: None)

    with pytest.raises(RuntimeError):
        service_runner.run_async_service(factory, service_name="boom_service")


def test_run_async_service_handles_missing_sighup(monkeypatch, caplog):
    async def factory():
        pass

    real_signal = signal.signal

    def fake_signal(signum, handler):
        if signum == signal.SIGHUP:
            raise AttributeError("no signal")
        return real_signal(signum, handler)

    monkeypatch.setattr(service_runner, "setup_logging", lambda name: None)
    monkeypatch.setattr(service_runner.signal, "signal", fake_signal)
    monkeypatch.setattr(service_runner, "ensure_single_instance_sync", lambda name: None)

    with caplog.at_level("DEBUG"):
        service_runner.run_async_service(factory, service_name="sig_service", ignore_sighup=True, logger_name="test.logger")

    assert any("SIGHUP not available" in record.message for record in caplog.records)
