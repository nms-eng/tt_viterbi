![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Viterbi Decoder with Convolutional Encoder (K=3, rate 1/2)

A Tiny Tapeout project from RV College of Engineering (ECE): a rate-1/2, constraint-length-3 **(7,5) convolutional encoder** and a **hard-decision Viterbi decoder**, with a built-in channel-error injector so the whole encode, corrupt, decode chain can be shown on one 1x1 tile.

- Top module: `tt_um_rvce_viterbi_k3`
- Sources: `src/project.v` (Tiny Tapeout wrapper, pins, loopback), `src/viterbi_k3.v` (encoder, ACS unit, decoder)
- Decoder: 4 states, 3-bit normalised path metrics, 12-deep register-exchange survivor memory
- Corrects any 1 or 2 channel bit errors (free distance 5); a saturating counter reports how many were corrected
- Full documentation, pin map and test procedure: [docs/info.md](docs/info.md)

## Verification

`test/test.py` (cocotb + Icarus Verilog) contains 10 tests:

- encoder output vs. the generator polynomials
- clean loopback over random data, `DEC_VALID` timing
- every single symbol-bit error at every position in a block
- all near-adjacent double errors plus a random sample of the remaining pairs
- terminated mode, error counter and saturation, external-symbol mode
- cycle-by-cycle bit-exact comparison with a Python reference model on 1500 steps of random garbage input (random data, symbols, error flips, LOOP and TERM), which exercises all tie-breaking and the metric width
- streaming (`EN` held high) and hold behaviour, plus the `CLR` pin

Run it locally:

```sh
cd test
pip install -r requirements.txt
make
```

## Interface

| Pin | Function |
|---|---|
| `ui_in[0]` | DIN: data bit for the encoder |
| `ui_in[2:1]` | RX1:RX0: received symbol (when LOOP = 0) |
| `ui_in[3]` | EN: one trellis step |
| `ui_in[4]` | LOOP: decoder fed by the on-chip encoder |
| `ui_in[6:5]` | ERR1:ERR0: flip symbol bits (error injection) |
| `ui_in[7]` | TERM: read decision from state 0 |
| `uo_out[0]` / `[1]` | DEC_BIT / DEC_VALID |
| `uo_out[3:2]` | Last encoder symbol |
| `uo_out[4]` | ERR_NOW |
| `uo_out[7:5]` | ERR_CNT: errors corrected (saturates at 7) |
| `uio_out[1:0]` / `[3:2]` | Best decoder state / encoder state |
| `uio_out[4]` | ERR_SAT |
| `uio_in[5]` | CLR: synchronous clear |

## Repository layout

- `src/project.v`: Tiny Tapeout wrapper (pins)
- `src/viterbi_k3.v`: convolutional encoder, ACS unit and Viterbi decoder
- `test/`: cocotb testbench (`cd test && make`)
- `info.yaml`: Tiny Tapeout project metadata and pinout
- `docs/info.md`: datasheet text

## Build

The GitHub Actions in `.github/workflows` harden the design with [LibreLane](https://www.zerotoasiccourse.com/terminology/librelane/) and run the tests. To build locally, see the [local hardening guide](https://www.tinytapeout.com/guides/local-hardening/).

## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip. To learn more, visit https://tinytapeout.com.

## Resources

- [FAQ](https://tinytapeout.com/faq/)
- [Digital design lessons](https://tinytapeout.com/digital_design/)
- [Enabling GitHub Pages for the results page](https://tinytapeout.com/faq/#my-github-action-is-failing-on-the-pages-part)
