# Python-Getting-Started

Short, readable Python examples for the Tabor **Proteus** AWG / AWT. Each one sends the
SCPI commands itself, in order and as documented in the Proteus manual, so you can follow
the script and the manual side by side.

[proteus-driver](https://github.com/Tabor-Electronics/proteus-driver) only opens the
connection and moves the bytes, so the same script runs on the driver's **simulator** (no
instrument needed), over LAN, or on a PXIe module, by changing `--address`.

## Examples

| Example | What it shows |
|---|---|
| [`awt_iq.py`](examples/awt_iq.py) | A pulsed carrier through the IQ path (DUC), sequenced with a task table, captured back through the DDC at the same frequency, with I and Q plotted. Free-running or triggered from the task. |
| [`awt_direct.py`](examples/awt_direct.py) | The same pulse timing in direct mode, with no carrier: plain pulses straight from the DAC at 9 GS/s, captured as real samples from the ADC, with no up- or down-conversion. Measures pulse width and period. |

More to come: pulse modulation, CW, Wi-Fi, FMCW, the S-band radar and dual-channel examples.

## Install (Anaconda)

In an Anaconda Prompt:

```
cd %USERPROFILE%\PycharmProjects
git clone https://github.com/Tabor-Electronics/Python-Getting-Started.git
cd Python-Getting-Started
conda create -n proteus-examples python=3.12 numpy matplotlib pytest -y
conda activate proteus-examples
pip install "proteus-driver[lan] @ git+https://github.com/Tabor-Electronics/proteus-driver.git"
```

The last line installs the driver straight from GitHub. `[lan]` adds what it needs to talk to
an instrument over the network; use `[lan,dll]` for PXIe as well.

`conda env create -f environment.yml` does the same as the `conda create` and `pip install`
lines in one step.

If you already have proteus-driver cloned next to this folder (for example, to work on the
driver), install that copy instead:

```
pip install -e "..\proteus-driver[lan]"
```

## Run

```
python examples\awt_iq.py                              # simulator
python examples\awt_iq.py --address 192.168.1.50       # Proteus on the LAN
python examples\awt_iq.py --address dll:12             # PXIe Proteus in slot 12
python examples\awt_iq.py --cf 2.4e9 --trigger task    # another carrier, task-triggered
python examples\awt_iq.py --help                       # every option
python examples\awt_direct.py                          # the same pulses, direct mode, no carrier
```

`awt_iq.py` and `awt_direct.py` play on **TX 1** and capture on **RX 1**: cable them together, with an
attenuator. The simulator models that cable.

## Running on an instrument

1. **Cable it.** Connect **TX 1 to RX 1** through an attenuator (20 dB is a safe start). Both
   examples use those ports; `--tx` and `--rx` pick others, such as `--tx 3 --rx 2`.
2. **Free the instrument.** Close Proteus Studio and Wave Design Studio: only one program
   should talk to the instrument at a time.
3. **Find its IP address** on the instrument's screen, or with **Find on LAN** in Proteus
   Studio (then close Studio again).
4. **Run**, in an Anaconda Prompt:

   ```
   conda activate proteus-examples
   cd %USERPROFILE%\PycharmProjects\Python-Getting-Started
   python examples\awt_iq.py --address 192.168.1.50
   python examples\awt_direct.py --address 192.168.1.50
   ```

   Each prints its setup, captures once and opens a plot. Close the plot and the output is
   switched off.

**Things to try:**

- `--trigger task`: every capture starts at the pulse, so the first pulse sits at t = 0 on
  every run. The trigger comes from the task table, inside the instrument.
- `--cf 2.4e9` (awt_iq.py): another carrier frequency.
- `--help`: every option.

**PXIe** instead of LAN: `--address dll:12` (your slot number). This needs Tabor's Proteus
driver installed and the driver's `dll` extra:

```
pip install "proteus-driver[lan,dll] @ git+https://github.com/Tabor-Electronics/proteus-driver.git"
```

**If the plot is flat:** check the cable and the attenuator, try `--trigger free`, and make sure
no other program is connected to the instrument.

## How the examples are written

- **Every SCPI command is in the script**, in the order it is sent. The comments say what each
  group does, and the command names match the Proteus manual.
- **Every command is checked.** A small `scpi()` helper sends the command and reads
  `:SYST:ERR?` straight after, so a refusal names the command that caused it.
- **The rules are checked first**, before anything is sent: rates, segment lengths (×64 in
  direct mode, ×32 IQ pairs in IQ mode) and capture lengths (×96).
- **DAC and ADC data are built and unpacked in the script:** unsigned 16-bit DAC codes
  (mid-scale = 0 V), I and Q interleaved for IQ, 12-bit ADC codes (mid-scale 2048), and
  offset-binary DDC words (mid-scale 16384).
- **What was learned on hardware is in the comments.** For example, direct mode needs
  `:SOUR:INT NONE` as well as `:SOUR:MODE DIR`, and channels are selected with `:INST:CHAN`.
- **The driver is only the connection:** `Proteus.connect()` for the simulator, LAN or PXIe;
  `write` / `query` for commands; and the binary block transfer for waveforms and captures.

## Tests

```
pytest
```

Runs every example on the simulator.

## Licence

MIT — see [LICENSE](LICENSE).
