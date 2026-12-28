# 0006. CPU first, GPU optional

Status: accepted

**Decision.** Lock CPU builds of PyTorch. The device is a setting, and requesting CUDA without support
fails with a clear error.

**Evidence.** Full pipeline at 640: median 43.8 ms and 25 FPS on the reference CPU with synthetic
motion. See [the benchmark](../evidence/phase-00-cpu.json).

**Consequences.** Development and CI need no GPU. A cloud CPU will probably be slower than this laptop,
so the host must be measured before it is chosen. The GPU build is a separate,
unlocked environment; Phase 01 measured about twice the CPU's total throughput on an RTX 4060 Laptop.
