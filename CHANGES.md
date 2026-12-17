# Changes (dashboard cleanup + fixes)

## Dashboard
- One sidebar (users, Eb/N0, code type, "More settings"), one Run button. Every number shown comes from that run.
- Results tab: before (fixed PIC-LMS) vs after (adaptive PIC-LMS) on the same received signal:
  BER, packets delivered (AES-GCM tag verified), receiver processing time, total time to send all data
  (air time + processing, with retransmissions until every packet decrypts), and the difference.
- Sanity check: every receiver compared with the single-user theoretical BER limit.
- Sweeps tab: BER vs Eb/N0 with theory line; before/after vs number of users.
- Blockchain tab: records the run's packets as transactions (integrity = AES-GCM verified), mines, audits.

## Bug fixes in secure_cdma_blockchain_network (same functions, same structure)
1. `interference_estimator.adaptive_lms_refinement`: the final decision was a plain matched filter, which
   threw away PIC's cancellation, and the un-normalised step diverged at high load. Now NLMS step + decision
   keeps the PIC cancellation. Same mu values.
2. `cdma_simulator.py`: `2 * rx_bits_pic - 1` on uint8 wrapped 0 -> 255 (MAI estimate in the thousands). Cast to signed.
3. `cdma_simulator.py`: SIR now sums interference over all interferers (it was a per-pair average, flat in user count).

## Why the old results looked too good
- The "SNR" slider was per-chip SNR: "6 dB" was ~21 dB Eb/N0, so BER was 0 everywhere.
- Default codes were orthogonal Walsh codes, so there was no interference to cancel (SIR showed 120 dB).
- "Throughput" was bits / Python run time, i.e. CPU speed.
- Packets were marked valid on the chain if batch BER < 0.2.
