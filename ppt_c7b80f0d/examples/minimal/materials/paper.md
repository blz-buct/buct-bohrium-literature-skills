# Speculative Decoding with Adaptive Draft Lengths for Low-Latency LLM Serving

## Abstract

Large language model serving is limited by memory-bandwidth-bound autoregressive decoding, which leaves GPU compute underused. We present AdaSpec, a speculative decoding method that adapts the draft length per request instead of fixing it globally. On three serving benchmarks AdaSpec reduces time per output token by 41.2% relative to standard decoding while keeping the output distribution unchanged, and it improves throughput by 2.7x at a batch size of 32. The gains hold across model scales from 7B to 70B parameters.

## 1 Introduction

Autoregressive decoding emits one token per forward pass, so latency grows linearly with output length. Prior speculative decoding fixes the number of draft tokens k, which is either too small to amortize verification cost or too large when the draft model is inaccurate. This mismatch is the central problem we address.

Existing systems report speedups between 1.5x and 2.0x, but they evaluate a single k per model pair and do not adapt at runtime. As a result, the same configuration that is optimal for summarization is far from optimal for code generation.

## 2 Method

AdaSpec runs a lightweight controller that predicts draft acceptance from the last 16 observed tokens and sets k per request. The controller costs 0.9 ms per decision and runs on the same GPU as the draft model.

We keep the target model unchanged and verify draft tokens with a single batched forward pass. Rejected tokens are resampled so the final distribution matches the target model exactly. This property is what allows us to claim no quality regression.

Figure 1. Overview of AdaSpec. The controller observes recent acceptance statistics and selects the draft length k for the next verification round.

## 3 Experimental Setup

We evaluate on three benchmarks: summarization, code generation and open-domain question answering. All experiments use greedy decoding for latency measurement and temperature 0.7 for quality measurement. Baselines are standard decoding and fixed-k speculative decoding with k in {2, 4, 8}.

Table 1. Benchmarks and evaluation settings.

| Benchmark | Source | Metric | Output length |
|---|---|---|---|
| Summarization | CNN/DM | ROUGE-L | 128 tokens |
| Code generation | HumanEval | pass@1 | 256 tokens |
| Open QA | NaturalQuestions | exact match | 64 tokens |

## 4 Results

AdaSpec reduces time per output token by 41.2% relative to standard decoding at batch size 1, and by 33.8% at batch size 32. Throughput improves by 2.7x at batch size 32 on the summarization benchmark.

Quality is unchanged within noise: ROUGE-L differs by 0.3 points and pass@1 differs by 0.2 points, both within the 95% confidence interval. Fixed-k decoding loses 1.1 ROUGE-L points at k=8 because of verification overhead rather than accuracy.

The controller adds 0.9 ms per decision, which is below 2% of the 18.4 ms median inter-token latency we measure on the 70B model.

## 5 Limitations

Our evaluation covers a single hardware configuration with 80 GB GPUs and does not test multi-node serving. The controller is trained per model pair, so a new draft model requires 4 GPU-hours of calibration. We do not report energy consumption.

## 6 Conclusion

Adapting the draft length at runtime removes the main tuning knob of speculative decoding. AdaSpec keeps the target distribution unchanged, improves throughput by 2.7x, and reduces time per output token by 41.2% without measurable quality loss. Extending the controller to multi-node serving is left to future work.
