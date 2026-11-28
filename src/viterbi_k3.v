/*
 * Copyright (c) 2026 RV College of Engineering
 * SPDX-License-Identifier: Apache-2.0
 *
 * viterbi_k3.v
 * Rate-1/2, constraint-length K=3 convolutional encoder (generators 7,5 octal)
 * and a hard-decision Viterbi decoder for the same code.
 *
 * Code definition
 *   state s = {u[n-1], u[n-2]}            (2 bits, 4 states)
 *   c0 = u[n] ^ u[n-1] ^ u[n-2]           generator G0 = 111b = 7 octal
 *   c1 = u[n]          ^ u[n-2]           generator G1 = 101b = 5 octal
 *   next state = {u[n], u[n-1]}
 *   symbol sent per input bit = {c1, c0}
 *
 * Decoder structure
 *   - 4 path metrics (3 bit, normalised by subtracting the minimum every step)
 *   - 4 add-compare-select (ACS) units, one per destination state
 *   - register-exchange survivor memory: every state keeps the last D decoded
 *     bits of its own survivor path; the oldest bit of the best state (or of
 *     state 0 in terminated mode) is the decoded output
 *   - the amount subtracted during normalisation is accumulated in a
 *     saturating counter = Hamming distance to the closest valid path
 *     = number of channel bit errors the decoder had to explain
 */

`default_nettype none

// ---------------------------------------------------------------------------
// Convolutional encoder
// ---------------------------------------------------------------------------
module cc_encoder_k3 (
    input  wire       clk,
    input  wire       clr,        // synchronous clear (active high)
    input  wire       step,       // advance the encoder by one input bit
    input  wire       din,        // data bit
    output wire [1:0] sym,        // {c1,c0} for the current din (combinational)
    output reg  [1:0] sym_q,      // last symbol that was shifted out (registered)
    output reg  [1:0] state       // {u[n-1], u[n-2]}
);

  assign sym = {din ^ state[0], din ^ state[1] ^ state[0]};

  always @(posedge clk) begin
    if (clr) begin
      state <= 2'b00;
      sym_q <= 2'b00;
    end else if (step) begin
      state <= {din, state[1]};
      sym_q <= sym;
    end
  end

endmodule

// ---------------------------------------------------------------------------
// One add-compare-select unit.
// Two candidate predecessors (a, b): new metric = min(pm_a+bm_a, pm_b+bm_b).
// sel = 1 when predecessor b wins (ties go to a, so the result is deterministic).
// ---------------------------------------------------------------------------
module acs_unit (
    input  wire [2:0] pm_a,
    input  wire [1:0] bm_a,
    input  wire [2:0] pm_b,
    input  wire [1:0] bm_b,
    output wire [2:0] m,
    output wire       sel
);

  wire [2:0] m_a = pm_a + {1'b0, bm_a};
  wire [2:0] m_b = pm_b + {1'b0, bm_b};

  assign sel = (m_b < m_a);
  assign m   = sel ? m_b : m_a;

endmodule

// ---------------------------------------------------------------------------
// Viterbi decoder
// ---------------------------------------------------------------------------
module viterbi_dec_k3 #(
    parameter D = 12                 // survivor depth (decode latency in steps)
) (
    input  wire       clk,
    input  wire       clr,           // synchronous clear (active high)
    input  wire       step,          // consume one received symbol
    input  wire [1:0] sym,           // received symbol {c1,c0}
    input  wire       term,          // 1: read decision from state 0 (terminated block)
    output reg        dec_bit,       // decoded bit, D-1 steps behind the input
    output reg        dec_valid,     // high once D symbols have been consumed
    output reg  [2:0] err_cnt,       // saturating count of channel errors corrected
    output reg        err_now,       // last step needed a non-zero branch cost
    output reg  [1:0] best_state     // state with the smallest path metric
);

  // ---- branch metrics (Hamming distance, 0..2) ----------------------------
  function [1:0] ham(input [1:0] x, input [1:0] y);
    reg [1:0] d;
    begin
      d   = x ^ y;
      ham = {d[1] & d[0], d[1] ^ d[0]};
    end
  endfunction

  // Expected symbols {c1,c0} on every trellis edge (old state -> new state):
  //   0->0: 00   1->0: 11   2->1: 01   3->1: 10
  //   0->2: 11   1->2: 00   2->3: 10   3->3: 01
  wire [1:0] bm_0_0 = ham(sym, 2'b00);
  wire [1:0] bm_1_0 = ham(sym, 2'b11);
  wire [1:0] bm_2_1 = ham(sym, 2'b01);
  wire [1:0] bm_3_1 = ham(sym, 2'b10);
  wire [1:0] bm_0_2 = ham(sym, 2'b11);
  wire [1:0] bm_1_2 = ham(sym, 2'b00);
  wire [1:0] bm_2_3 = ham(sym, 2'b10);
  wire [1:0] bm_3_3 = ham(sym, 2'b01);

  // ---- state ----------------------------------------------------------------
  reg [2:0]   pm0, pm1, pm2, pm3;           // path metrics
  reg [D-1:0] sr0, sr1, sr2, sr3;           // survivor (decoded-bit) registers
  reg [3:0]   step_cnt;                     // saturates at D

  // ---- add-compare-select ---------------------------------------------------
  wire [2:0] m0, m1, m2, m3;
  wire       sel0, sel1, sel2, sel3;

  acs_unit acs0 (.pm_a(pm0), .bm_a(bm_0_0), .pm_b(pm1), .bm_b(bm_1_0), .m(m0), .sel(sel0));
  acs_unit acs1 (.pm_a(pm2), .bm_a(bm_2_1), .pm_b(pm3), .bm_b(bm_3_1), .m(m1), .sel(sel1));
  acs_unit acs2 (.pm_a(pm0), .bm_a(bm_0_2), .pm_b(pm1), .bm_b(bm_1_2), .m(m2), .sel(sel2));
  acs_unit acs3 (.pm_a(pm2), .bm_a(bm_2_3), .pm_b(pm3), .bm_b(bm_3_3), .m(m3), .sel(sel3));

  // ---- minimum metric and best state (ties go to the lower index) ---------
  wire       lt01   = (m1 < m0);
  wire [2:0] min01  = lt01 ? m1 : m0;
  wire [1:0] idx01  = lt01 ? 2'd1 : 2'd0;
  wire       lt23   = (m3 < m2);
  wire [2:0] min23  = lt23 ? m3 : m2;
  wire [1:0] idx23  = lt23 ? 2'd3 : 2'd2;
  wire       lt_all = (min23 < min01);
  wire [2:0] min_m  = lt_all ? min23 : min01;
  wire [1:0] best_n = lt_all ? idx23 : idx01;

  // ---- survivor register exchange ------------------------------------------
  // New state {a,b} was entered with decoded bit a, from predecessor {b,sel}.
  wire [D-1:0] nsr0 = {(sel0 ? sr1[D-2:0] : sr0[D-2:0]), 1'b0};
  wire [D-1:0] nsr1 = {(sel1 ? sr3[D-2:0] : sr2[D-2:0]), 1'b0};
  wire [D-1:0] nsr2 = {(sel2 ? sr1[D-2:0] : sr0[D-2:0]), 1'b1};
  wire [D-1:0] nsr3 = {(sel3 ? sr3[D-2:0] : sr2[D-2:0]), 1'b1};

  // ---- saturating error counter --------------------------------------------
  wire [3:0] err_sum = {1'b0, err_cnt} + {1'b0, min_m};

  // ---- registered decision output (reads the registers, one clock later) ---
  wire [D-1:0] sr_sel = term ? sr0 :
                        (best_state == 2'd0) ? sr0 :
                        (best_state == 2'd1) ? sr1 :
                        (best_state == 2'd2) ? sr2 : sr3;

  always @(posedge clk) begin
    if (clr) begin
      pm0        <= 3'd0;      // encoder starts in state 0: favour it
      pm1        <= 3'd4;
      pm2        <= 3'd4;
      pm3        <= 3'd4;
      sr0        <= {D{1'b0}};
      sr1        <= {D{1'b0}};
      sr2        <= {D{1'b0}};
      sr3        <= {D{1'b0}};
      step_cnt   <= 4'd0;
      err_cnt    <= 3'd0;
      err_now    <= 1'b0;
      best_state <= 2'd0;
    end else if (step) begin
      pm0        <= m0 - min_m;
      pm1        <= m1 - min_m;
      pm2        <= m2 - min_m;
      pm3        <= m3 - min_m;
      sr0        <= nsr0;
      sr1        <= nsr1;
      sr2        <= nsr2;
      sr3        <= nsr3;
      best_state <= best_n;
      err_now    <= (min_m != 3'd0);
      err_cnt    <= err_sum[3] ? 3'd7 : err_sum[2:0];
      if (step_cnt != D[3:0]) step_cnt <= step_cnt + 4'd1;
    end
  end

  always @(posedge clk) begin
    if (clr) begin
      dec_bit   <= 1'b0;
      dec_valid <= 1'b0;
    end else begin
      dec_bit   <= sr_sel[D-1];
      dec_valid <= (step_cnt == D[3:0]);
    end
  end

endmodule
