# Benchmarks

Phase 09, 2026-12-29. **These are speeds, not accuracy.** Earlier measurements without containers are in the phase reports.

## How it was measured

`scripts/benchmark_container.py` starts the server's image, exactly as it would be deployed, with a limit on
processors and memory. Simulated visitors then behave as the browser does: 1280x720 frames of SYNTHETIC motion over one real photo, at
30 a second, analysed at 640 px with four lines, a region and speed. Raw results:
[phase-09-container-cpu.json](evidence/phase-09-container-cpu.json) and [phase-09-soak-cpu.json](evidence/phase-09-soak-cpu.json).

**The computer is a laptop with an Intel i9-13900HX. A rented processor is slower**, by an amount that is unknown until it is measured there. Visitors
and server were on one computer, so no real network is included.

## Live sessions

Frames a second for each visitor, and the time from sending a frame to its result (95th percentile).

| Size | 1 session | 2 | 3 | 4 |
|---|---|---|---|---|
| 1 processor, 2 GB | 18.8, 68 ms | 10.6, 113 ms | 6.4, 182 ms | 5.0, 233 ms |
| 2 processors, 2 GB | 25.5, 47 ms | 15.1, 85 ms | 10.2, 109 ms | 7.6, 145 ms |
| 2 processors, 4 GB | 27.2, 45 ms | 15.5, 74 ms | 9.8, 118 ms | 7.6, 141 ms |
| 4 processors, 4 GB | 29.9, 42 ms | 20.4, 60 ms | 13.1, 88 ms | 9.8, 117 ms |

The model alone took 45, 29, 27 and 20 ms (median, one session). More memory changes nothing; more processors do, but less than in proportion.

## Uploads and memory

| Size | Start until ready | Idle | Highest, with file cache | 17.9 s sample video took |
|---|---|---|---|---|
| 1 processor, 2 GB | 2.9 s | 315 MB | 401 MB | 29.6 s |
| 2 processors, 2 GB | 2.4 s | 308 MB | 387 MB | 19.0 s |
| 2 processors, 4 GB | 2.4 s | 325 MB | 395 MB | 19.2 s |
| 4 processors, 4 GB | 2.3 s | 325 MB | 403 MB | 14.5 s |

The model is loaded before the server says it is ready, so "idle" is also the memory after loading it. No upload was left on disk. The first start of all containers took
15 s; a restart of the server alone 2 s.

| Other | |
|---|---|
| Images | Server 1.95 GB (most of it is PyTorch), website 99 MB, PostgreSQL's own |
| Database and web containers | 59 MB and 16 MB of memory |
| Temporary disk | At most 100 MB for each upload held, so 200 MB with 2 |
| Database growth | About 0.45 KB for each crossing: 62.9 MB for 141,300 in Phase 07. Two sessions day and night with 1,000 vehicles an hour would level off near 650 MB after 30 days |

## Ten minutes without a break

Two sessions ran for 10 minutes while a third visitor connected and vanished 143 times. 14,307 frames were analysed. Memory rose from 311 to 367 MB in the first minutes, then stayed
between 367 and 378 MB. Other work ran on the computer at the time, so the speed of this run means nothing. Hours or days were not tested.

## Recommended size

| | Minimum | Recommended |
|---|---|---|
| Processors | 1, for one session | **2** |
| Memory | 2 GB | **4 GB** |
| Disk | 20 GB | 40 GB |

The running containers need under 1 GB. The rest is for the operating system and for building new images on the server.

**Limits that follow:**

- **2 live sessions.** In simulation, fast vehicles are missed below about 12 frames a second ([COUNTING.md](COUNTING.md)). Two processors give 15 with two sessions,
  and 10 with three. On a slower rented processor this may have to become 1.
- **2 videos held**, one of them being analysed. A longer queue would only mean longer waits.
- **1.5 GB for the server's container**, almost four times the highest use. One hostile video may use up to 1.5 GB in its own process, and is stopped before the server is.
- **10 minutes for a session**, 20 for an analysis.
- **No automatic scaling.** Sessions live in one process, so a second copy would not share them. A larger processor is the way to grow.
- **Processor, not GPU**, at this size. On this laptop's GPU two sessions got about 26 frames a second each in Phase 01. It becomes worth its price from about four sessions.
