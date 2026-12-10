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
    with pytest.raises(SystemExit):
        run(monkeypatch, capsys, "awt_iq", "--no-plot", "--on", "100")


def test_awt_iq_refuses_a_dac_clock_above_9gs(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        run(monkeypatch, capsys, "awt_iq", "--no-plot", "--iq-rate", "1.25e9")


def test_awt_iq_sends_the_documented_commands(monkeypatch, capsys):
    """The script's own SCPI, in order: the DUC setup and the task table."""
    import awt_iq
    sent = []
    real = awt_iq.connect

    def spy(address):
        p = real(address)
        orig = p.write
        p.write = lambda cmd: (sent.append(cmd), orig(cmd))[1]
        return p
    monkeypatch.setattr(awt_iq, "connect", spy)
    run(monkeypatch, capsys, "awt_iq", "--no-plot")
    i = sent.index(":SOUR:MODE DUC")
    assert sent[i:i + 5] == [":SOUR:MODE DUC", ":SOUR:INT X8", ":SOUR:IQM ONE",
                             ":FREQ:RAST 9000000000", ":SOUR:NCO:CFR1 1000000000"]
    assert ":TASK:COMP:DTR ON" in sent and ":SOUR:FUNC:MODE TASK" in sent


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
    with pytest.raises(SystemExit):
        run(monkeypatch, capsys, "awt_direct", "--no-plot", "--fs", "12e9")


def test_awt_direct_plot_runs(monkeypatch, capsys):
    import matplotlib.pyplot as plt
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    assert "Connected to" in run(monkeypatch, capsys, "awt_direct", "--length", "9600")


def test_awt_direct_switches_interpolation_off(monkeypatch, capsys):
    import awt_direct
    sent = []
    real = awt_direct.connect

    def spy(address):
        p = real(address)
        p.write(":INST:CHAN 1")
        p.write(":SOUR:INT X8")                         # left over from IQ use
        orig = p.write
        p.write = lambda cmd: (sent.append(cmd), orig(cmd))[1]
        return p
    monkeypatch.setattr(awt_direct, "connect", spy)
    out = run(monkeypatch, capsys, "awt_direct", "--no-plot")
    assert sent.index(":SOUR:MODE DIR") < sent.index(":SOUR:INT NONE") < sent.index(":TRAC:DEF 1,2048")
    assert "pulse 228 ns wide" in out
