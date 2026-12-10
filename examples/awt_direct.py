"""Direct mode on a Proteus AWT: the same pulses as awt_iq.py, with no RF modulation or demodulation.

What it does
------------
1. TX (channel 1) plays pulses straight from the DAC (direct mode: no DUC, no NCO). Every
   sample is written by this script and played as it is, at 9 GS/s:
     - segment 1, "on":  2048 samples at full scale  -> 228 ns
     - segment 2, "off": 2048 samples at 0 V         -> 228 ns
     - a task table plays the pulse once, then the gap 20 times (4.78 us period), and repeats.
   That's the same timing as awt_iq.py, but there is no carrier: the pulse is a plain
   rectangle, straight out of the DAC.
2. RX (input 1) samples the input directly with the 12-bit ADC (no DDC) at 5.4 GS/s:
   96,000 samples, 17.8 us.
3. The trace is plotted in volts-ish (fraction of the ADC's full scale), and the pulse width
   and period are measured from it.

Cable TX 1 to RX 1, with an attenuator. On the simulator the cable is simulated.

    python awt_direct.py                         # simulator, no hardware
    python awt_direct.py --address 192.168.1.50  # a Proteus on the LAN
    python awt_direct.py --address dll:12        # a PXIe Proteus in slot 12
    python awt_direct.py --trigger task          # capture starts at the pulse

Compare with awt_iq.py: there the pulses are complex samples at 1.125 GS/s that the
up-converter puts on a carrier, and the down-converter takes off again. Here every sample
goes straight to the DAC at 9 GS/s and comes straight back from the ADC, so what you capture
is the pulse itself.
"""
from __future__ import annotations

import argparse

import numpy as np
from proteus_driver import Proteus, afg
from proteus_driver.digitizer import ADC_MID, Digitizer, ScopeSettings
from proteus_driver.tasks import Task, write_task_table


def connect(address: str) -> Proteus:
    """'sim', an IP address, or 'dll' / 'dll:<slot>' for PXIe."""
    if address == "sim":
        return Proteus.connect("sim")            # TX 1 is looped back to RX 1
    if address.startswith("dll"):
        slot = address.partition(":")[2]
        return Proteus.connect("dll", slot_id=int(slot) if slot else None)
    return Proteus.connect("lan", host=address)


def setup_tx(p: Proteus, ch: int, fs: float, on_len: int, off_len: int,
             gap_loops: int) -> None:
    """Load the pulse and the gap in direct mode, then sequence them with a task table."""
    # Samples run from -1 to +1. The pulse sits at full scale and the gap at 0 (mid-scale, 0 V).
    on = np.ones(on_len)
    off = np.zeros(off_len)

    # Load each segment straight to the DAC. play_samples() also puts the channel in direct
    # mode, switches interpolation off and sets the 9 GS/s clock; output stays off for now.
    afg.play_samples(p, ch, on, fs, segment=1, output=False)
    afg.play_samples(p, ch, off, fs, segment=2, output=False)

    # The same task table as awt_iq.py: the pulse (which fires the digitizer trigger),
    # then the gap 20 times.
    write_task_table(p, ch, [
        Task(segment=1, digitizer_trigger=True),
        Task(segment=2, loops=gap_loops),
    ])

    with p.lock:
        p.write(f":INST:CHAN {ch}")
        p.write(":OUTP ON")

    period = (on_len + off_len * gap_loops) / fs
    print(f"TX {ch}: {on_len / fs * 1e9:.0f} ns pulse every {period * 1e6:.2f} us, "
          f"direct mode at {fs / 1e9:g} GS/s")


def capture(p: Proteus, rx: int, rate: float, length: int, trigger: str):
    """One direct capture: real samples, scaled to the ADC's full scale (-1..+1)."""
    dig = Digitizer(p)
    dig.configure(ScopeSettings(channel=rx, sample_rate=rate, length=length, trigger=trigger))
    x = (dig.acquire().astype(float) - ADC_MID) / ADC_MID
    print(f"RX {rx}: {x.size} samples at {dig.actual_rate / 1e9:g} GS/s "
          f"({x.size / dig.actual_rate * 1e6:.1f} us), "
          f"{'triggered from the task' if trigger.startswith('TASK') else 'free run'}")
    return x, dig.actual_rate


def measure(x: np.ndarray, rate: float) -> dict:
    """Pulse width and period from the trace: find where the pulse is on, then the edges."""
    v = x - np.median(x)                         # height above the 0 V baseline
    on = v > 0.5 * v.max()
    edges = np.flatnonzero(np.diff(on.astype(int)))
    rises = edges[~on[edges]] + 1                # off -> on
    falls = edges[on[edges]] + 1                 # on -> off
    widths = [f - r for r in rises for f in falls[falls > r][:1]]
    return {"first_sample_on": bool(on[0]),
            "width_ns": float(np.median(widths)) / rate * 1e9 if widths else float("nan"),
            "period_us": float(np.median(np.diff(rises))) / rate * 1e6 if rises.size > 1
            else float("nan"),
            "level": float(v[on].mean())}


def plot(x: np.ndarray, rate: float) -> None:
    import matplotlib.pyplot as plt

    t_us = np.arange(x.size) / rate * 1e6
    fig, ax = plt.subplots(figsize=(10, 4.5))
    fig.suptitle("Direct capture (no DDC)")
    ax.plot(t_us, x, lw=0.6)
    ax.set(xlabel="Time (us)", ylabel="Fraction of ADC full scale", ylim=(-1.05, 1.05))
    ax.grid(alpha=0.4)
    plt.show()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--address", default="sim", help="sim, an IP address, or dll[:slot]")
    ap.add_argument("--tx", type=int, default=1, help="TX channel (default 1)")
    ap.add_argument("--rx", type=int, default=1, choices=(1, 2), help="RX input (default 1)")
    ap.add_argument("--fs", type=float, default=9e9, help="DAC sample rate (default 9 GS/s)")
    ap.add_argument("--on", type=int, default=2048, help="pulse length, samples (x64)")
    ap.add_argument("--off", type=int, default=2048, help="gap segment length, samples (x64)")
    ap.add_argument("--gap-loops", type=int, default=20, help="times the gap plays per period")
    ap.add_argument("--adc-rate", type=float, default=5.4e9, help="ADC sample rate")
    ap.add_argument("--length", type=int, default=96000, help="samples to capture (x96)")
    ap.add_argument("--trigger", choices=("free", "task"), default="free")
    ap.add_argument("--no-plot", action="store_true", help="print a summary instead of plotting")
    a = ap.parse_args()

    with connect(a.address) as p:
        print("Connected to", p.idn)
        try:
            setup_tx(p, a.tx, a.fs, a.on, a.off, a.gap_loops)
            x, rate = capture(p, a.rx, a.adc_rate, a.length,
                              "TASK1" if a.trigger == "task" else "CPU")
        finally:
            with p.lock:                       # leave the output off
                p.write(f":INST:CHAN {a.tx}")
                p.write(":OUTP OFF")

    m = measure(x, rate)
    print(f"measured: pulse {m['width_ns']:.0f} ns wide, every {m['period_us']:.2f} us, "
          f"level {m['level']:.2f} of full scale, "
          f"first sample {'on' if m['first_sample_on'] else 'off'}")
    if not a.no_plot:
        plot(x, rate)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
