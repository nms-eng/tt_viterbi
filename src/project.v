/*
 * Copyright (c) 2026 RV College of Engineering
 * SPDX-License-Identifier: Apache-2.0
 *
 * tt_um_rvce_viterbi_k3
 * Rate-1/2, K=3 (7,5) convolutional encoder + hard-decision Viterbi decoder
 * with a built-in channel-error injector, for Tiny Tapeout.
 *
 * Pin map
 *   ui_in[0]  DIN     data bit for the encoder
 *   ui_in[1]  RX0     received symbol bit c0 (used when LOOP = 0)
 *   ui_in[2]  RX1     received symbol bit c1 (used when LOOP = 0)
 *   ui_in[3]  EN      pulse high for one clock = advance encoder and decoder one step
 *   ui_in[4]  LOOP    1: decoder input = encoder output (internal loopback)
 *   ui_in[5]  ERR0    flip bit c0 of the symbol going into the decoder
 *   ui_in[6]  ERR1    flip bit c1 of the symbol going into the decoder
 *   ui_in[7]  TERM    1: read decoded bit from state 0 (terminated block)
 *
 *   uo_out[0] DEC_BIT    decoded bit (D-1 = 11 steps behind the input)
 *   uo_out[1] DEC_VALID  high once 12 steps have been consumed
 *   uo_out[2] ENC_C0     last encoder symbol, bit c0
 *   uo_out[3] ENC_C1     last encoder symbol, bit c1
 *   uo_out[4] ERR_NOW    last step needed a non-zero branch cost (an error was seen)
 *   uo_out[7:5] ERR_CNT  saturating count of channel errors corrected so far
 *
 *   uio[1:0]  BEST_STATE decoder state with the smallest path metric   (output)
 *   uio[3:2]  ENC_STATE  encoder shift register {u[n-1],u[n-2]}        (output)
 *   uio[4]    ERR_SAT    ERR_CNT has saturated at 7                    (output)
 *   uio[5]    CLR        synchronous clear of encoder + decoder        (input)
 *   uio[7:6]  unused                                                   (input)
 */

`default_nettype none

module tt_um_rvce_viterbi_k3 (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  wire din  = ui_in[0];
  wire [1:0] rx = ui_in[2:1];
  wire step = ui_in[3];
  wire loop = ui_in[4];
  wire [1:0] err_inject = ui_in[6:5];
  wire term = ui_in[7];

  // reset or software clear
  wire clr = ~rst_n | uio_in[5];

  // ---------------- Encoder ----------------
  wire [1:0] enc_sym;
  wire [1:0] enc_sym_q;
  wire [1:0] enc_state;

  cc_encoder_k3 u_enc (
      .clk  (clk),
      .clr  (clr),
      .step (step),
      .din  (din),
      .sym  (enc_sym),
      .sym_q(enc_sym_q),
      .state(enc_state)
  );

  // ---------------- Channel (loopback + error injector) ----------------
  wire [1:0] chan_sym = (loop ? enc_sym : rx) ^ err_inject;

  // ---------------- Decoder ----------------
  wire       dec_bit;
  wire       dec_valid;
  wire [2:0] err_cnt;
  wire       err_now;
  wire [1:0] best_state;

  viterbi_dec_k3 #(
      .D(12)
  ) u_dec (
      .clk       (clk),
      .clr       (clr),
      .step      (step),
      .sym       (chan_sym),
      .term      (term),
      .dec_bit   (dec_bit),
      .dec_valid (dec_valid),
      .err_cnt   (err_cnt),
      .err_now   (err_now),
      .best_state(best_state)
  );

  // ---------------- Pin assignments ----------------
  assign uo_out  = {err_cnt, err_now, enc_sym_q[1], enc_sym_q[0], dec_valid, dec_bit};
  assign uio_out = {3'b000, (err_cnt == 3'd7), enc_state, best_state};
  assign uio_oe  = 8'b0001_1111;

  // List all unused inputs to prevent warnings
  wire _unused = &{ena, uio_in[7:6], uio_in[4:0], 1'b0};

endmodule
