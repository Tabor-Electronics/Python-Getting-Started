# Python-Getting-Started

Short, readable Python examples for the Tabor **Proteus** AWG / AWT, written on
[proteus-driver](https://github.com/Tabor-Electronics/proteus-driver)
([documentation](https://tabor-electronics.github.io/proteus-driver/)).

Every example runs on the driver's **simulator** first, so you can try it without an
instrument, then on a real Proteus by adding `--address`.

## Examples

| Example | What it shows |
|---|---|
| [`awt_iq.py`](examples/awt_iq.py) | A pulsed carrier through the IQ path (DUC), sequenced with a task table, captured back through the DDC at the same frequency, with I and Q plotted. Free-running or triggered from the task. |
| [`awt_direct.py`](examples/awt_direct.py) | The same pulse timing in direct mode, with no carrier: plain pulses straight from the DAC at 9 GS/s, captured as real samples from the ADC, with no up- or down-conversion. Measures pulse width and period. |

More to come: pulse modulation, CW, Wi-Fi, FMCW, the S-band radar and dual-channel examples.

## Install (Anaconda)

```
cd %USERPROFILE%\PycharmProjects
git clone https://github.com/Tabor-Electronics/Python-Getting-Started.git
cd Python-Getting-Started
conda env create -f environment.yml
conda activate proteus-examples
```

The environment file installs proteus-driver straight from GitHub. If you already have a
cloned proteus-driver (for example, to work on the driver), install that instead with
`pip install -e ..\proteus-driver[lan]`.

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

## What the driver does for you

These examples started as scripts that sent every SCPI command by hand. With the driver:

- **No hand-built DAC codes.** Waveforms are numbers from −1 to +1 (complex for IQ); the
  driver converts them to the format the model needs.
- **The proven command sequences.** Uploads, the IQ path, task tables and captures use the
  sequences confirmed on hardware.
- **Errors name the command.** Every command is checked, so a failure says which one the
  instrument refused, instead of a silent bad output.
- **Rate rules are checked.** An IQ rate above 2.5 GS/s or a DAC clock above 9 GS/s is refused
  with a hint, before anything is sent.
- **The same code for LAN, PXIe and the simulator.** Only the connect line changes.

## Tests

```
pytest
```

Runs every example on the simulator.

## Licence

MIT — see [LICENSE](LICENSE).
