# SPDX-FileCopyrightText: © 2026 RV College of Engineering
# SPDX-License-Identifier: Apache-2.0
#
# cocotb verification of tt_um_rvce_viterbi_k3
# (rate-1/2, K=3 (7,5) convolutional encoder + hard-decision Viterbi decoder).
#
# The reference model below is written from the code definition (generator
# polynomials) and builds its trellis edge table by *running the encoder*, so it
# shares no hand-written tables with the RTL.

import itertools
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

D = 12  # survivor depth of the RTL

# ---------------------------------------------------------------------------
# Pin helpers
# ---------------------------------------------------------------------------
DIN, RX0, RX1, EN, LOOP, ERR0, ERR1, TERM = (1 << i for i in range(8))
CLR = 1 << 5  # uio_in[5]


def ui(din=0, rx=0, en=0, loop=0, err=0, term=0):
    return (
        (din & 1)
        | ((rx & 3) << 1)
        | ((en & 1) << 3)
        | ((loop & 1) << 4)
        | ((err & 3) << 5)
        | ((term & 1) << 7)
    )


def unpack(uo, uio):
    return dict(
        dec_bit=uo & 1,
        dec_valid=(uo >> 1) & 1,
        enc_sym=(uo >> 2) & 3,
        err_now=(uo >> 4) & 1,
        err_cnt=(uo >> 5) & 7,
        best=uio & 3,
        enc_state=(uio >> 2) & 3,
        sat=(uio >> 4) & 1,
    )


# ---------------------------------------------------------------------------
# Reference model (bit-exact, includes tie-breaking)
# ---------------------------------------------------------------------------
def enc_step(state, u):
    s1, s0 = (state >> 1) & 1, state & 1
    c0 = u ^ s1 ^ s0
    c1 = u ^ s0
    return (u << 1) | s1, (c1 << 1) | c0


def ham(x, y):
    d = x ^ y
    return (d & 1) + (d >> 1)


EDGES = {}
for _s in range(4):
    for _u in (0, 1):
        _ns, _sym = enc_step(_s, _u)
        EDGES[(_s, _ns)] = _sym


class Ref:
    def __init__(self):
        self.clr()

    def clr(self):
        self.pm = [0, 4, 4, 4]
        self.sr = [0] * 4
        self.cnt = 0
        self.err = 0
        self.err_now = 0
        self.best = 0
        self.enc = 0
        self.enc_sym_q = 0

    def step(self, din, rx, loop, err):
        enc_state, enc_sym = enc_step(self.enc, din)
        sym = (enc_sym if loop else rx) ^ err
        self.enc, self.enc_sym_q = enc_state, enc_sym
        new_pm, new_sr = [0] * 4, [0] * 4
        for ns in range(4):
            a, b = ns >> 1, ns & 1
            pa, pb = (b << 1), (b << 1) | 1
            ma = self.pm[pa] + ham(sym, EDGES[(pa, ns)])
            mb = self.pm[pb] + ham(sym, EDGES[(pb, ns)])
            assert ma <= 7 and mb <= 7
            m, p = (mb, pb) if mb < ma else (ma, pa)
            new_pm[ns] = m
            new_sr[ns] = ((self.sr[p] << 1) | a) & ((1 << D) - 1)
        mn = min(new_pm)
        self.best = min(range(4), key=lambda i: (new_pm[i], i))
        self.pm = [m - mn for m in new_pm]
        self.sr = new_sr
        self.err_now = int(mn != 0)
        self.err = min(7, self.err + mn)
        if self.cnt != D:
            self.cnt += 1

    def dec(self, term):
        s = 0 if term else self.best
        return (self.sr[s] >> (D - 1)) & 1, int(self.cnt == D)


def golden_encode(bits):
    st, out = 0, []
    for u in bits:
        st, sym = enc_step(st, u)
        out.append(sym)
    return out


# ---------------------------------------------------------------------------
# DUT helpers
# ---------------------------------------------------------------------------
async def reset_dut(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="us").start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await FallingEdge(dut.clk)


async def soft_clear(dut):
    """Pulse the CLR pin (uio[5]) for one clock."""
    dut.ui_in.value = 0
    dut.uio_in.value = CLR
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.uio_in.value = 0
    await FallingEdge(dut.clk)


def sample(dut):
    return unpack(int(dut.uo_out.value), int(dut.uio_out.value))


async def do_step(dut, din=0, rx=0, loop=0, err=0, term=0):
    """One trellis step: EN high for one clock, then one idle clock so the
    registered decision output has caught up. Outputs are sampled half a clock
    later so that gate-level delays have settled."""
    dut.ui_in.value = ui(din, rx, 1, loop, err, term)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui(din, rx, 0, loop, err, term)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    return sample(dut)


async def decode_block(dut, bits, flips=(), term=0):
    """Encode `bits` through the on-chip encoder in loopback, injecting the
    errors in `flips` = [(step, bitpos)], with 2 tail zeros + D flush zeros.
    Returns (decoded bits, final status)."""
    full = list(bits) + [0] * (2 + D)
    err_at = {}
    for step, pos in flips:
        err_at[step] = err_at.get(step, 0) ^ (1 << pos)
    dec, o = [], None
    for i, u in enumerate(full):
        o = await do_step(dut, din=u, loop=1, err=err_at.get(i, 0), term=term)
        if o["dec_valid"]:
            dec.append(o["dec_bit"])
    return dec[: len(bits)], o


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
@cocotb.test()
async def test_reset_and_pin_directions(dut):
    await reset_dut(dut)
    o = sample(dut)
    assert o == dict(dec_bit=0, dec_valid=0, enc_sym=0, err_now=0, err_cnt=0,
                     best=0, enc_state=0, sat=0), o
    assert int(dut.uio_oe.value) == 0b0001_1111


@cocotb.test()
async def test_encoder_matches_golden(dut):
    """External-symbol mode: the encoder output must follow the (7,5) code."""
    await reset_dut(dut)
    rnd = random.Random(1)
    bits = [rnd.getrandbits(1) for _ in range(300)]
    gold = golden_encode(bits)
    st = 0
    for u, g in zip(bits, gold):
        o = await do_step(dut, din=u)
        st, _ = enc_step(st, u)
        assert o["enc_sym"] == g, (u, o, g)
        assert o["enc_state"] == st


@cocotb.test()
async def test_loopback_clean(dut):
    """No channel errors: decoded stream equals the input, valid after D steps."""
    await reset_dut(dut)
    rnd = random.Random(2)
    bits = [rnd.getrandbits(1) for _ in range(120)]
    dec, o = await decode_block(dut, bits)
    assert dec == bits
    assert o["err_cnt"] == 0 and not o["sat"]

    # dec_valid must rise exactly when the D-th symbol has been consumed
    await soft_clear(dut)
    for i in range(D + 3):
        o = await do_step(dut, din=1, loop=1)
        assert o["dec_valid"] == int(i + 1 >= D), (i, o)


@cocotb.test()
async def test_every_single_error_corrected(dut):
    """Flip each of the symbol bits, one at a time, anywhere in the block."""
    await reset_dut(dut)
    rnd = random.Random(3)
    bits = [rnd.getrandbits(1) for _ in range(24)]
    for step in range(len(bits) + 2):
        for pos in (0, 1):
            await soft_clear(dut)
            dec, o = await decode_block(dut, bits, [(step, pos)])
            assert dec == bits, (step, pos)
            assert o["err_cnt"] == 1, (step, pos, o)


@cocotb.test()
async def test_double_errors_corrected(dut):
    """The code has free distance 5, so any two channel errors are correctable."""
    await reset_dut(dut)
    rnd = random.Random(4)
    bits = [rnd.getrandbits(1) for _ in range(20)]
    positions = [(s, p) for s in range(len(bits) + 2) for p in (0, 1)]
    pairs = list(itertools.combinations(positions, 2))
    # every adjacent / near-adjacent pair, plus a random sample of the rest
    near = [pr for pr in pairs if abs(pr[0][0] - pr[1][0]) <= 3]
    far = rnd.sample([pr for pr in pairs if pr not in near], 60)
    for a, b in near + far:
        await soft_clear(dut)
        dec, o = await decode_block(dut, bits, [a, b])
        assert dec == bits, (a, b)
        assert o["err_cnt"] == 2, (a, b, o)


@cocotb.test()
async def test_terminated_mode(dut):
    """TERM=1 reads state 0; with a zero tail that is the correct path."""
    await reset_dut(dut)
    rnd = random.Random(5)
    bits = [rnd.getrandbits(1) for _ in range(30)]
    await soft_clear(dut)
    dec, _ = await decode_block(dut, bits, [(7, 0), (19, 1)], term=1)
    assert dec == bits


@cocotb.test()
async def test_error_counter_and_saturation(dut):
    await reset_dut(dut)
    rnd = random.Random(6)
    bits = [rnd.getrandbits(1) for _ in range(120)]
    # 3 well separated errors -> counter reads 3
    dec, o = await decode_block(dut, bits, [(10, 0), (30, 1), (50, 0)])
    assert dec == bits and o["err_cnt"] == 3 and not o["sat"]
    # 9 well separated errors -> counter saturates at 7 and ERR_SAT is set
    await soft_clear(dut)
    dec, o = await decode_block(dut, bits, [(8 + 11 * k, k & 1) for k in range(9)])
    assert dec == bits
    assert o["err_cnt"] == 7 and o["sat"] == 1

    # ERR_NOW pulses on the step that contains the error
    await soft_clear(dut)
    for i in range(20):
        o = await do_step(dut, din=i & 1, loop=1, err=(1 if i == 15 else 0))
        assert o["err_now"] == int(i == 15), (i, o)


@cocotb.test()
async def test_external_symbol_mode(dut):
    """LOOP=0: symbols come in on RX0/RX1 (what a real receiver would do)."""
    await reset_dut(dut)
    rnd = random.Random(7)
    bits = [rnd.getrandbits(1) for _ in range(60)]
    syms = golden_encode(bits + [0] * (2 + D))
    syms[13] ^= 0b01
    syms[40] ^= 0b11  # two errors inside one symbol
    dec = []
    for s in syms:
        o = await do_step(dut, rx=s)
        if o["dec_valid"]:
            dec.append(o["dec_bit"])
    assert dec[: len(bits)] == bits


@cocotb.test()
async def test_bit_exact_vs_model_on_random_stimulus(dut):
    """Garbage in: random data, random received symbols, random error flips,
    random LOOP/TERM. Every output of the RTL must equal the reference model on
    every step, which also exercises all tie-breaking and the metric width."""
    await reset_dut(dut)
    rnd = random.Random(8)
    ref = Ref()
    for n in range(1500):
        din, rx = rnd.getrandbits(1), rnd.getrandbits(2)
        loop, err, term = rnd.getrandbits(1), rnd.getrandbits(2), rnd.getrandbits(1)
        if rnd.random() < 0.7:
            err = 0
        if n % 400 == 399:  # occasional soft clear
            await soft_clear(dut)
            ref.clr()
        o = await do_step(dut, din, rx, loop, err, term)
        ref.step(din, rx, loop, err)
        db, dv = ref.dec(term)
        exp = dict(dec_bit=db, dec_valid=dv, enc_sym=ref.enc_sym_q,
                   err_now=ref.err_now, err_cnt=ref.err, best=ref.best,
                   enc_state=ref.enc, sat=int(ref.err == 7))
        assert o == exp, (n, o, exp)


@cocotb.test()
async def test_streaming_and_hold(dut):
    """EN held high = one step per clock (decision output trails by one clock);
    EN low freezes everything."""
    await reset_dut(dut)
    rnd = random.Random(9)
    ref = Ref()
    prev_dec = (0, 0)
    dut.ui_in.value = 0
    for n in range(200):
        din = rnd.getrandbits(1)
        dut.ui_in.value = ui(din, 0, 1, 1, 0, 0)
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        ref.step(din, 0, 1, 0)
        o = sample(dut)
        assert (o["dec_bit"], o["dec_valid"]) == prev_dec, n
        assert o["err_cnt"] == ref.err and o["enc_state"] == ref.enc
        prev_dec = ref.dec(0)
    # hold: EN low for 50 clocks, nothing may change
    dut.ui_in.value = ui(1, 3, 0, 1, 3, 0)
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    before = sample(dut)
    await ClockCycles(dut.clk, 50)
    await FallingEdge(dut.clk)
    assert sample(dut) == before

    # CLR (uio[5]) returns the whole design to the reset state
    await soft_clear(dut)
    o = sample(dut)
    assert o["dec_valid"] == 0 and o["err_cnt"] == 0 and o["enc_state"] == 0
