"""Every example runs on the simulator, so they can't silently break when the driver changes.
Run:  pytest"""
import sys
from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")                      # no windows during tests
EXAMPLES = Path(__file__).parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES))


def run(monkeypatch, capsys, module, *args):
    monkeypatch.setattr(sys, "argv", [f"{module}.py", *args])
    mod = __import__(module)
    assert mod.main() == 0
    return capsys.readouterr().out


def test_awt_iq_prints_the_setup(monkeypatch, capsys):
    out = run(monkeypatch, capsys, "awt_iq", "--no-plot")
    assert "228 ns pulse every 4.78 us at 1 GHz, DAC clock 9 GS/s" in out
    assert "2400 IQ samples at 140.625 MS/s" in out


def test_awt_iq_task_trigger_starts_on_the_pulse(monkeypatch, capsys):
    out = run(monkeypatch, capsys, "awt_iq", "--no-plot", "--trigger", "task")
    assert "first sample on" in out and "triggered from the task" in out


def test_awt_iq_pulse_level_and_duty(monkeypatch, capsys):
    out = run(monkeypatch, capsys, "awt_iq", "--no-plot", "--cf", "2.4e9")
    level = float(out.split("pulse level ")[1].split(",")[0])
    duty = float(out.split("on for ")[1].split(" %")[0])
    assert level == pytest.approx(0.707, abs=0.05)          # |1 + 1j| x the sim's loopback gain
    assert duty == pytest.approx(228 / 4780 * 100, abs=2)   # pulse width / period


def test_awt_iq_plot_runs(monkeypatch, capsys):
    import matplotlib.pyplot as plt
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    assert "Connected to" in run(monkeypatch, capsys, "awt_iq")


def test_awt_iq_refuses_an_illegal_pulse_length(monkeypatch, capsys):
    with pytest.raises(ValueError, match="multiple of 32"):
        run(monkeypatch, capsys, "awt_iq", "--no-plot", "--on", "100")


def measured(out):
    m = out.split("measured: ")[1]
    width = float(m.split("pulse ")[1].split(" ns")[0])
    period = float(m.split("every ")[1].split(" us")[0])
    return width, period, "first sample on" in m


def test_awt_direct_makes_the_same_pulses_as_awt_iq(monkeypatch, capsys):
    out = run(monkeypatch, capsys, "awt_direct", "--no-plot")
    assert "direct mode at 9 GS/s" in out
    width, period, _ = measured(out)
    assert width == pytest.approx(228, abs=5) and period == pytest.approx(4.78, abs=0.02)


def test_awt_direct_task_trigger_starts_on_the_pulse(monkeypatch, capsys):
    out = run(monkeypatch, capsys, "awt_direct", "--no-plot", "--trigger", "task")
    assert measured(out)[2]


def test_awt_direct_refuses_a_dac_rate_above_9gs(monkeypatch, capsys):
    with pytest.raises(ValueError):
        run(monkeypatch, capsys, "awt_direct", "--no-plot", "--fs", "12e9")


def test_awt_direct_plot_runs(monkeypatch, capsys):
    import matplotlib.pyplot as plt
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    assert "Connected to" in run(monkeypatch, capsys, "awt_direct", "--length", "9600")
