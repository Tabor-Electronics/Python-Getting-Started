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
3. The trace is plotted as a fraction of the ADC's full scale, and the pulse width and period
   are measured from it.

Every SCPI command is in this file, in the order it is sent, as documented in the Proteus
manual. proteus-driver only opens the connection (simulator, LAN or PXIe) and moves the bytes.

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
from proteus_driver import Proteus

DAC_MAX = 65535            # 16-bit DAC codes: 0 .. 65535, mid-scale (0 V) = 32768
ADC_MID = 2048             # 12-bit ADC codes: 0 .. 4095, mid-scale (0 V) = 2048


# --------------------------------------------------------------------------------------------
# Talking to the instrument
# --------------------------------------------------------------------------------------------
def connect(address: str) -> Proteus:
    """'sim', an IP address, or 'dll' / 'dll:<slot>' for PXIe."""
    if address == "sim":
        return Proteus.connect("sim")            # TX 1 is looped back to RX 1
    if address.startswith("dll"):
        slot = address.partition(":")[2]
        return Proteus.connect("dll", slot_id=int(slot) if slot else None)
    return Proteus.connect("lan", host=address)


def scpi(p: Proteus, cmd: str) -> None:
    """Send one command, then read the error queue, so a mistake names the command."""
    p.write(cmd)
    err = p.query(":SYST:ERR?")
    if not err.lstrip("+").startswith("0"):
        raise RuntimeError(f"the instrument rejected {cmd!r}: {err}")


def send_data(p: Proteus, header: str, data: bytes) -> None:
    """Send a binary block (IEEE 488.2 '#<n><length><bytes>') after a command header."""
    p.t.write_binary(header, data)
    err = p.query(":SYST:ERR?")
    if not err.lstrip("+").startswith("0"):
        raise RuntimeError(f"the instrument rejected {header} ({len(data)} bytes): {err}")


def read_data(p: Proteus, query: str, num_bytes: int) -> bytes:
    """Send a query that answers with a binary block, and return its bytes."""
    return p.t.read_binary(query, num_bytes)


# --------------------------------------------------------------------------------------------
# TX: two segments in direct mode, and a task table
# --------------------------------------------------------------------------------------------
def to_dac(x: np.ndarray) -> bytes:
    """Samples (-1..+1) -> unsigned 16-bit DAC codes, little-endian.

    16-bit is right for the P9484M and most Proteus models at every rate; the P908x models
    take 8-bit samples (one byte each, 0..255)."""
    codes = np.round((np.clip(x, -1, 1) + 1) / 2 * DAC_MAX)
    return codes.astype("<u2").tobytes()


def write_segment(p: Proteus, segment: int, data: bytes) -> None:
    """Define a segment, select it, and write its samples."""
    scpi(p, f":TRAC:DEF {segment},{len(data) // 2}")
    scpi(p, f":TRAC:SEL {segment}")
    send_data(p, ":TRAC:DATA 0,#", data)


def setup_tx(p: Proteus, ch: int, fs: float, on_len: int, off_len: int,
             gap_loops: int) -> None:
    scpi(p, "*CLS")                              # start with an empty error queue
    scpi(p, f":INST:CHAN {ch}")                  # (:INST:CHAN, not :INST:SEL, on current firmware)
    scpi(p, ":SOUR:MODE DIR")                    # direct mode: no up-converter
    scpi(p, ":SOUR:INT NONE")                    # :SOUR:MODE DIR alone leaves an earlier X8 on, and
                                                 # the samples would play at 1/8 of the clock
    scpi(p, f":FREQ:RAST {fs:.12g}")             # the DAC clock: one sample per clock, up to 9 GS/s
    scpi(p, ":INIT:CONT ON")
    scpi(p, ":TRAC:DEL:ALL")

    # Segment 1, "on": full scale. Segment 2, "off": 0 (mid-scale, 0 V).
    # Direct-mode segments are a multiple of 64 samples.
    write_segment(p, 1, to_dac(np.ones(on_len)))
    write_segment(p, 2, to_dac(np.zeros(off_len)))

    # Task table: task 1 plays the pulse and fires the digitizer trigger (DTR);
    # task 2 plays the gap `gap_loops` times; then back to task 1.
    scpi(p, ":TASK:COMP:LENG 2")
    scpi(p, ":TASK:COMP:SEL 1")
    scpi(p, ":TASK:COMP:SEGM 1")
    scpi(p, ":TASK:COMP:DTR ON")
    scpi(p, ":TASK:COMP:NEXT1 2")
    scpi(p, ":TASK:COMP:SEL 2")
    scpi(p, ":TASK:COMP:SEGM 2")
    scpi(p, f":TASK:COMP:LOOP {gap_loops}")
    scpi(p, ":TASK:COMP:NEXT1 1")
    scpi(p, ":TASK:COMP:WRITE")
    scpi(p, ":SOUR:FUNC:MODE TASK")

    scpi(p, ":OUTP ON")

    period = (on_len + off_len * gap_loops) / fs
    print(f"TX {ch}: {on_len / fs * 1e9:.0f} ns pulse every {period * 1e6:.2f} us, "
          f"direct mode at {fs / 1e9:g} GS/s")


# --------------------------------------------------------------------------------------------
# RX: one direct capture
# --------------------------------------------------------------------------------------------
def capture(p: Proteus, rx: int, rate: float, length: int, trigger: str):
    scpi(p, ":DIG:MODE SING")                    # single-channel mode: up to 5.4 GS/s
    scpi(p, f":DIG:FREQ {rate:.12g}")
    scpi(p, f":DIG:CHAN:SEL {rx}")
    scpi(p, ":DIG:CHAN:STATE ENAB")
    scpi(p, ":DIG:CHAN:RANG HIGH")               # input range: HIGH, MED or LOW
    scpi(p, f":DIG:TRIG:SOURCE {trigger}")       # CPU = free run; TASK1 = from the task table
    scpi(p, f":DIG:ACQuire:FRAM:DEF 1,{length}")  # one frame of `length` samples (x96)
    scpi(p, ":DIG:ACQuire:FRAM:CAPT 1,1")

    # Capture one frame.
    scpi(p, ":DIG:INIT ON")
    scpi(p, ":DIG:TRIG:IMM")
    scpi(p, ":DIG:INIT OFF")

    # Read it back: 12-bit ADC codes, one 16-bit word each.
    scpi(p, ":DIG:DATA:SEL ALL")
    scpi(p, ":DIG:DATA:TYPE FRAM")
    num_bytes = int(float(p.query(":DIG:DATA:SIZE?")))
    scpi(p, f":DIG:CHAN:SEL {rx}")
    raw = read_data(p, ":DIG:DATA:READ?", num_bytes)
    actual = float(p.query(":DIG:FREQ?"))       # the rate the digitizer really runs at

    x = (np.frombuffer(raw, dtype="<u2").astype(float) - ADC_MID) / ADC_MID
    print(f"RX {rx}: {x.size} samples at {actual / 1e9:g} GS/s "
          f"({x.size / actual * 1e6:.1f} us), "
          f"{'triggered from the task' if trigger.startswith('TASK') else 'free run'}")
    return x, actual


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

    # Check the rules before sending anything.
    if not 0.1e9 <= a.fs <= 9e9:
        ap.error("the DAC sample rate must be 0.1 to 9 GS/s")
    if a.on % 64 or a.off % 64:
        ap.error("direct-mode segment lengths must be a multiple of 64 samples")
    if a.length % 96:
        ap.error("the capture length must be a multiple of 96 samples")

    with connect(a.address) as p:
        print("Connected to", p.query("*IDN?"))
        try:
            setup_tx(p, a.tx, a.fs, a.on, a.off, a.gap_loops)
            x, rate = capture(p, a.rx, a.adc_rate, a.length,
                              "TASK1" if a.trigger == "task" else "CPU")
        finally:
            p.write(f":INST:CHAN {a.tx}")        # leave the output off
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
