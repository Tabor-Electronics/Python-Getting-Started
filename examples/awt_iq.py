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

Every SCPI command is in this file, in the order it is sent, as documented in the Proteus
manual. proteus-driver only opens the connection (simulator, LAN or PXIe) and moves the bytes.

Cable TX 1 to RX 1, with an attenuator. On the simulator the cable is simulated.

    python awt_iq.py                            # simulator, no hardware
    python awt_iq.py --address 192.168.1.50     # a Proteus on the LAN
    python awt_iq.py --address dll:12           # a PXIe Proteus in slot 12
    python awt_iq.py --cf 2.4e9 --trigger task  # another carrier; capture starts at the pulse
"""
from __future__ import annotations

import argparse

import numpy as np
from proteus_driver import Proteus

DAC_MAX = 65535            # 16-bit DAC codes: 0 .. 65535, mid-scale (0 V) = 32768
DDC_MID = 16384            # DDC output words are offset binary around 16384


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
# TX: two IQ segments, the DUC, and a task table
# --------------------------------------------------------------------------------------------
def iq_to_dac(i: np.ndarray, q: np.ndarray) -> bytes:
    """I and Q (-1..+1) -> unsigned 16-bit codes, interleaved I,Q,I,Q,... little-endian."""
    codes = np.empty(2 * len(i))
    codes[0::2] = np.round((np.clip(i, -1, 1) + 1) / 2 * DAC_MAX)
    codes[1::2] = np.round((np.clip(q, -1, 1) + 1) / 2 * DAC_MAX)
    return codes.astype("<u2").tobytes()


def write_segment(p: Proteus, segment: int, data: bytes) -> None:
    """Define a segment, select it, and write its samples."""
    num_words = len(data) // 2                   # 16-bit words (I and Q both count)
    scpi(p, f":TRAC:DEF {segment},{num_words}")
    scpi(p, f":TRAC:SEL {segment}")
    send_data(p, ":TRAC:DATA 0,#", data)


def setup_tx(p: Proteus, ch: int, iq_rate: float, cf: float, on_len: int, off_len: int,
             gap_loops: int) -> None:
    scpi(p, "*CLS")                              # start with an empty error queue
    scpi(p, f":INST:CHAN {ch}")                  # (:INST:CHAN, not :INST:SEL, on current firmware)
    scpi(p, ":FREQ:RAST 2.5e9")                  # write the segments in 16-bit DAC mode (<= 2.5 GS/s)
    scpi(p, ":INIT:CONT ON")
    scpi(p, ":TRAC:DEL:ALL")

    # Segment 1, "on": I and Q both at full scale. Segment 2, "off": both at 0.
    # IQ segments are a multiple of 32 IQ pairs.
    write_segment(p, 1, iq_to_dac(np.ones(on_len), np.ones(on_len)))
    write_segment(p, 2, iq_to_dac(np.zeros(off_len), np.zeros(off_len)))

    # The IQ path: digital up-converter, interpolation x8, one interleaved IQ stream,
    # DAC clock = IQ rate x 8, NCO at the centre frequency.
    scpi(p, ":SOUR:MODE DUC")
    scpi(p, ":SOUR:INT X8")
    scpi(p, ":SOUR:IQM ONE")
    scpi(p, f":FREQ:RAST {iq_rate * 8:.12g}")    # IQ rate <= 2.5 GS/s, DAC clock <= 9 GS/s
    scpi(p, f":SOUR:NCO:CFR1 {cf:.12g}")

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

    period = (on_len + off_len * gap_loops) / iq_rate
    print(f"TX {ch}: {on_len / iq_rate * 1e9:.0f} ns pulse every {period * 1e6:.2f} us at "
          f"{cf / 1e9:g} GHz, DAC clock {iq_rate * 8 / 1e9:g} GS/s")


# --------------------------------------------------------------------------------------------
# RX: one capture through the DDC
# --------------------------------------------------------------------------------------------
def capture_iq(p: Proteus, rx: int, cf: float, adc_rate: float, samples: int,
               trigger: str) -> tuple[np.ndarray, float]:
    frame_len = 2 * samples                      # I and Q words; a multiple of 96

    scpi(p, ":DIG:MODE DUAL")                    # the DDC runs in dual-channel mode
    scpi(p, f":DIG:FREQ {adc_rate:.12g}")
    scpi(p, f":DIG:CHAN:SEL {rx}")
    scpi(p, ":DIG:DDC:MODE COMP")                # complex DDC: I + jQ
    scpi(p, f":DIG:DDC:CFR{rx} {cf:.12g}")       # tune the DDC's NCO to the carrier
    scpi(p, f":DIG:DDC:PHAS{rx} 0")
    scpi(p, ":DIG:DDC:CLKS AWG")                 # clock the DDC from the AWG: TX and RX stay locked
    scpi(p, ":DIG:CHAN:STATE ENAB")
    scpi(p, f":DIG:TRIG:SOURCE {trigger}")       # CPU = free run; TASK1 = from the task table
    scpi(p, f":DIG:ACQuire:FRAM:DEF 1,{frame_len}")
    scpi(p, ":DIG:ACQuire:FRAM:CAPT 1,1")

    # Capture one frame.
    scpi(p, ":DIG:INIT ON")
    scpi(p, ":DIG:TRIG:IMM")
    scpi(p, ":DIG:INIT OFF")

    # Read it back.
    scpi(p, ":DIG:DATA:SEL ALL")
    scpi(p, ":DIG:DATA:TYPE FRAM")
    num_bytes = int(float(p.query(":DIG:DATA:SIZE?")))
    scpi(p, f":DIG:CHAN:SEL {rx}")
    raw = read_data(p, ":DIG:DATA:READ?", num_bytes)

    # Each I or Q value arrives as an offset-binary word around 16384, in a 32-bit word
    # (upper half unused) or a 16-bit one: work out which from the byte count.
    word = "<u4" if num_bytes >= 4 * frame_len else "<u2"
    words = np.frombuffer(raw, dtype=word).astype(np.int64) - DDC_MID
    iq = (words[0::2] + 1j * words[1::2]) / DDC_MID

    iq_rate = adc_rate / 16                      # DDC decimation: 16
    print(f"RX {rx}: {iq.size} IQ samples at {iq_rate / 1e6:.3f} MS/s "
          f"({iq.size / iq_rate * 1e6:.1f} us), ADC {adc_rate / 1e9:g} GS/s, "
          f"{'triggered from the task' if trigger.startswith('TASK') else 'free run'}")
    return iq, iq_rate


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

    # Check the rules before sending anything.
    if a.iq_rate > 2.5e9 or a.iq_rate * 8 > 9e9:
        ap.error("the IQ rate must be <= 2.5 GS/s and IQ rate x 8 (the DAC clock) <= 9 GS/s")
    if a.on % 32 or a.off % 32:
        ap.error("IQ segment lengths must be a multiple of 32 samples")
    if a.samples % 48:
        ap.error("the capture must be a multiple of 48 IQ samples (96 words)")

    adc_rate = a.iq_rate * 8 / 4                 # a quarter of the DAC clock, as in the original

    with connect(a.address) as p:
        print("Connected to", p.query("*IDN?"))
        try:
            setup_tx(p, a.tx, a.iq_rate, a.cf, a.on, a.off, a.gap_loops)
            iq, rate = capture_iq(p, a.rx, a.cf, adc_rate, a.samples,
                                  "TASK1" if a.trigger == "task" else "CPU")
        finally:
            p.write(f":INST:CHAN {a.tx}")        # leave the output off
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
