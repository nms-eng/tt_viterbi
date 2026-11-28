<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

Noisy channels flip bits. A **convolutional code** protects a stream by sending two coded bits for every data bit, and the **Viterbi algorithm** finds the most likely data sequence that explains what was received. This tile contains both ends of that link plus a noise source, so the whole chain can be demonstrated on one chip.

### The code

Rate 1/2, constraint length K = 3, generators (7, 5) octal. With `u[n]` the current bit and `u[n-1]`, `u[n-2]` the two previous bits:

```
c0 = u[n] ^ u[n-1] ^ u[n-2]      (G0 = 111b = 7)
c1 = u[n]          ^ u[n-2]      (G1 = 101b = 5)
```

The encoder state is `{u[n-1], u[n-2]}` (4 states). The code has free distance 5, so any 2 channel bit errors are correctable.

### The decoder

- **Branch metrics**: Hamming distance between the received 2-bit symbol and the symbol expected on each of the 8 trellis edges.
- **4 add-compare-select units**, one per destination state, keep the cheapest of the two incoming paths. Ties always go to the lower-numbered predecessor.
- **Path metrics** are 3 bits wide and normalised every step (the minimum is subtracted). An exhaustive search of all reachable metric vectors shows the largest intermediate value is 7, so 3 bits can never overflow.
- **Register-exchange survivor memory**: each state stores the last 12 decoded bits of its own best path. The oldest bit of the best state is the output, so the decoded bit trails the input by 11 steps.
- **Error counter**: whatever is subtracted during normalisation is accumulated in a 3-bit saturating counter. It equals the Hamming distance to the closest valid path, i.e. the number of channel bit errors the decoder has corrected so far.

### Channel and loopback

The decoder input is `(LOOP ? encoder output : RX1:RX0) XOR {ERR1, ERR0}`. With `LOOP = 1` you can watch the full encode, corrupt, decode chain on a single chip using only the error-injection pins as the "channel".

### Pins

| Pin | Name | Description |
|-----|------|-------------|
| ui[0] | DIN | Data bit for the encoder |
| ui[1] | RX0 | Received symbol bit c0 (used when LOOP = 0) |
| ui[2] | RX1 | Received symbol bit c1 (used when LOOP = 0) |
| ui[3] | EN | Pulse high for one clock to advance encoder and decoder by one step |
| ui[4] | LOOP | 1 = decoder is fed from the encoder (internal loopback) |
| ui[5] | ERR0 | Flip bit c0 of the symbol entering the decoder |
| ui[6] | ERR1 | Flip bit c1 of the symbol entering the decoder |
| ui[7] | TERM | 1 = read the decision from state 0 (use with a 2-bit zero tail) |
| uo[0] | DEC_BIT | Decoded bit |
| uo[1] | DEC_VALID | High once 12 steps have been consumed |
| uo[2] | ENC_C0 | Last encoder output bit c0 |
| uo[3] | ENC_C1 | Last encoder output bit c1 |
| uo[4] | ERR_NOW | The last step needed a non-zero branch cost (an error was seen) |
| uo[7:5] | ERR_CNT | Saturating count of channel errors corrected |
| uio[1:0] | BEST_STATE | Decoder state with the smallest path metric (output) |
| uio[3:2] | ENC_STATE | Encoder shift register `{u[n-1], u[n-2]}` (output) |
| uio[4] | ERR_SAT | ERR_CNT has saturated at 7 (output) |
| uio[5] | CLR | Synchronous clear of encoder and decoder (input) |

## How to test

1. Hold `rst_n` low for a few clocks, then release it. Drive `uio[5]` (CLR) low.
2. Set `LOOP = 1`.
3. For each data bit: set `DIN`, pulse `EN` high for one clock, then wait one more clock before reading the outputs.
4. After 12 steps `DEC_VALID` goes high and `DEC_BIT` shows the first data bit; from then on it shows the next bit after every step.
5. To finish a message, send **2 zero bits** (the tail) followed by **12 more zero bits** to flush the decoder, collecting `DEC_BIT` the whole time.
6. To see error correction, set `ERR0` or `ERR1` high for one step. `ERR_NOW` blinks, `ERR_CNT` increments, and the decoded stream is unchanged.

With `EN` held high the design runs one step per clock; the registered decision output then trails the other outputs by one clock. With `EN` low everything holds.

To decode a real received stream, set `LOOP = 0` and present each received symbol on `RX1:RX0` while pulsing `EN`.

The cocotb testbench in `test/` checks the encoder against the generator polynomials, decodes a random 120-bit stream, corrects every possible single error in a 24-bit block and every double error within 3 steps of each other (plus a random sample of the other pairs), and compares every output of the chip, cycle by cycle, with an independent reference model on random garbage input.

## External hardware

None required. The Tiny Tapeout demo board's RP2040 can drive `ui_in` and read `uo_out` / `uio_out`; LEDs on `uo[7:0]` show the decoded bit, validity, last symbol and the error count live.

## Credits

We gratefully acknowledge the Center of Excellence (CoE) in Integrated Circuits and Systems (ICAS) and the Department of Electronics and Communication Engineering (ECE) for providing the necessary resources and guidance.

Special thanks to Dr. H V Ravish Aradhya (HoD - ECE), Dr. K R Usha Rani (Associate Dean - PG), Dr. K. S. Geetha (Vice Principal) and Dr. K. N. Subramanya (Principal) for their constant encouragement and support in facilitating this Tiny Tapeout SKY26E submission.
