"""IQ on a Proteus AWT: a pulsed carrier out through the DUC, captured back through the DDC.

What it does
------------
1. TX (channel 1) plays a pulsed carrier through the IQ path (DUC):
     - segment 1, "on":  256 IQ samples at full scale  -> 228 ns at 1.125 GS/s
     - segment 2, "off": 256 IQ samples at zero        -> 228 ns
     - a task table plays the pulse once, then the gap 20 times (4.78 us period), and repeats.
   The IQ samples are interpolated x8 (DAC clock 9 GS/s) and the NCO puts them at 1 GHz.
2. RX (input 1) captures through the DDC, tuned to the same 1 GHz: the ADC runs at a quarter
   of the DAC clock (2.25 GS/s), the DDC mixes down and decimates by 16, and 2400 complex
   samples come back (17 us at 140.6 MS/s).
3. I and Q are plotted. The pulses are at baseband now: DC blocks, 228 ns wide, every 4.78 us.
   How a pulse splits between I and Q depends on the phase between the TX and RX NCOs, which
   isn't fixed from one capture to the next; |I + jQ| (the pulse level) is.

Cable TX 1 to RX 1, with an attenuator. On the simulator the cable is simulated.

    python awt_iq.py                            # simulator, no hardware
    python awt_iq.py --address 192.168.1.50     # a Proteus on the LAN
    python awt_iq.py --address dll:12           # a PXIe Proteus in slot 12
    python awt_iq.py --cf 2.4e9 --trigger task  # another carrier; capture starts at the pulse

This is the AWT_IQ.py example rewritten on proteus-driver: the driver takes care of the SCPI,
the DAC and DDC data formats and the error checking, so this file is only about the signal.
"""
from __future__ import annotations

import argparse

import numpy as np
from proteus_driver import Proteus
from proteus_driver.rf import IQReceiver, set_duc, upload_iq
from proteus_driver.tasks import Task, write_task_table


def connect(address: str) -> Proteus:
    """'sim', an IP address, or 'dll' / 'dll:<slot>' for PXIe."""
    if address == "sim":
        return Proteus.connect("sim")            # TX 1 is looped back to RX 1
    if address.startswith("dll"):
        slot = address.partition(":")[2]
        return Proteus.connect("dll", slot_id=int(slot) if slot else None)
    return Proteus.connect("lan", host=address)


def setup_tx(p: Proteus, ch: int, iq_rate: float, cf: float, on_len: int, off_len: int,
             gap_loops: int) -> None:
    """Load the pulse and the gap, switch on the IQ path, and sequence them with a task table."""
    # The two segments, as complex baseband. Full scale is |I| and |Q| = 1, so
    # "on" = 1 + 1j (I and Q both at the top, as in the original script) and "off" = 0.
    on = np.full(on_len, 1 + 1j)
    off = np.zeros(off_len, dtype=complex)

    # Upload both first: each upload writes with the DAC at 2.5 GS/s (16-bit mode)...
    upload_iq(p, ch, on, segment=1)
    upload_iq(p, ch, off, segment=2)

    # ...then switch the DUC on once: interpolate x8 (1.125 GS/s -> 9 GS/s DAC clock) and mix
    # up to the centre frequency with the NCO.
    set_duc(p, ch, iq_rate=iq_rate, interpolation=8, cf=cf)

    # Task 1 plays the pulse and fires the digitizer trigger; task 2 plays the gap 20 times.
    write_task_table(p, ch, [
        Task(segment=1, digitizer_trigger=True),
        Task(segment=2, loops=gap_loops),
    ])

    with p.lock:
        p.write(f":INST:CHAN {ch}")
        p.write(":OUTP ON")

    period = (on_len + off_len * gap_loops) / iq_rate
    print(f"TX {ch}: {on_len / iq_rate * 1e9:.0f} ns pulse every {period * 1e6:.2f} us at "
          f"{cf / 1e9:g} GHz, DAC clock {iq_rate * 8 / 1e9:g} GS/s")


def capture_iq(p: Proteus, rx: int, cf: float, adc_rate: float, samples: int,
               trigger: str) -> tuple[np.ndarray, float]:
    """One DDC capture: complex samples around `cf`, scaled to about +/-1."""
    dig = IQReceiver(p)
    # The frame length counts I and Q words, two per complex sample (a multiple of 96).
    dig.configure(channel=rx, cf=cf, adc_rate=adc_rate, length=2 * samples, trigger=trigger)
    iq = dig.acquire_iq()
    print(f"RX {rx}: {iq.size} IQ samples at {dig.iq_rate / 1e6:.3f} MS/s "
          f"({iq.size / dig.iq_rate * 1e6:.1f} us), ADC {adc_rate / 1e9:g} GS/s, "
          f"{'triggered from the task' if trigger.startswith('TASK') else 'free run'}")
    return iq, dig.iq_rate


def plot(iq: np.ndarray, rate: float) -> None:
    import matplotlib.pyplot as plt

    t_us = np.arange(iq.size) / rate * 1e6
    fig, axs = plt.subplots(2, sharex=True, figsize=(10, 6))
    fig.suptitle("I & Q from the DDC")
    axs[0].plot(t_us, iq.real, color="tab:blue")
    axs[1].plot(t_us, iq.imag, color="tab:orange")
    axs[0].set_ylabel("I")
    axs[1].set_ylabel("Q")
    axs[1].set_xlabel("Time (us)")
    for ax in axs:
        ax.grid(alpha=0.4)
    plt.show()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--address", default="sim", help="sim, an IP address, or dll[:slot]")
    ap.add_argument("--tx", type=int, default=1, help="TX channel (default 1)")
    ap.add_argument("--rx", type=int, default=1, choices=(1, 2), help="RX input (default 1)")
    ap.add_argument("--cf", type=float, default=1e9, help="centre frequency, Hz (TX and RX)")
    ap.add_argument("--iq-rate", type=float, default=1.125e9, help="IQ sample rate (x8 = DAC)")
    ap.add_argument("--on", type=int, default=256, help="pulse length, IQ samples (x32)")
    ap.add_argument("--off", type=int, default=256, help="gap segment length, IQ samples (x32)")
    ap.add_argument("--gap-loops", type=int, default=20, help="times the gap plays per period")
    ap.add_argument("--samples", type=int, default=2400, help="IQ samples to capture (x48)")
    ap.add_argument("--trigger", choices=("free", "task"), default="free")
    ap.add_argument("--no-plot", action="store_true", help="print a summary instead of plotting")
    a = ap.parse_args()

    adc_rate = a.iq_rate * 8 / 4             # a quarter of the DAC clock, as in the original

    with connect(a.address) as p:
        print("Connected to", p.idn)
        try:
            setup_tx(p, a.tx, a.iq_rate, a.cf, a.on, a.off, a.gap_loops)
            iq, rate = capture_iq(p, a.rx, a.cf, adc_rate, a.samples,
                                  "TASK1" if a.trigger == "task" else "CPU")
        finally:
            with p.lock:                       # leave the output off
                p.write(f":INST:CHAN {a.tx}")
                p.write(":OUTP OFF")

    mag = np.abs(iq)
    on = mag > 0.5 * mag.max()
    print(f"pulse level {mag[on].mean():.3f}, on for {on.mean() * 100:.1f} % of the capture, "
          f"first sample {'on' if on[0] else 'off'}")
    if not a.no_plot:
        plot(iq, rate)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
