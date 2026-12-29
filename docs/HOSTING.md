# Hosting comparison

Prices were read on the providers' own pages on 2026-12-29, in the provider's currency and without tax.
**Nothing has been rented. On 2026-12-29 the owner decided not to rent a server for now.** RoadLens is finished as a project that runs in Docker on one computer. This page stays for later;
read the prices again then.

## What RoadLens needs

- One Linux process that stays running, with steady use of the processor while someone is monitoring
- WebSocket connections of 10 minutes
- HTTPS, because browsers give a page the camera only then
- 2 processors and 4 GB of memory ([why](BENCHMARKS.md#recommended-size)), and a place near the visitors, because every frame waits for its answer

## Options

| Option | Size | Monthly price | WebSocket | Nearest place to Sri Lanka | Fits as it is |
|---|---|---|---|---|---|
| **DigitalOcean**, shared processor | 2 vCPU, 4 GB | $24 | No limit of its own | Bangalore | Yes, whole Compose file |
| **DigitalOcean**, dedicated processor | 2 vCPU, 4 GB | $42 | As above | Bangalore | Yes |
| **Hetzner** CPX22, shared | 2 vCPU, 4 GB | €26.99 in Singapore, €16.99 in Helsinki | As above | Singapore | Yes. The page called it unavailable on that day |
| **Hetzner** CX23, shared | 2 vCPU, 4 GB | €5.99, Europe only | As above | Germany or Finland, far away | Yes. Also shown as unavailable |
| **Render**, managed containers | 2 CPU, 4 GB | $85, plus $6 or more for PostgreSQL | No limit, but ends at a new version or maintenance | Singapore | No: needs its own configuration, and its proxy's addresses |
| **Fly.io**, managed machines | 2 dedicated vCPU, 4 GB | $66; more in Singapore | Not checked | Singapore | No |
| **Google Cloud Run** | 2 vCPU, 4 GiB, always on | About $116 at the base rate; Singapore costs more | 60 minutes at most | Singapore | No: would need a separate database |
| **Separate website host**, such as a free static one, plus one of the above for the server | | Server price | | | Works, but gives two addresses, cross-origin rules and script hashes to keep right. It saves nothing, as Caddy uses 16 MB |

The Cloud Run figure is our sum: 2 × 2,628,000 s × $0.000018 + 4 × 2,628,000 s × $0.000002. When nobody visits it can stop, and then costs
less, but the first visitor waits for a start and restarts end sessions.

Render's free service has 512 MB. RoadLens uses 315 MB idle and 400 MB while analysing, so it might just start, but the
free processor share would be far too slow for live video. That was not tried. No free option is recommended.

## Distance from Sri Lanka

Time to open a connection, 15 times, from the development computer's home connection in Sri Lanka on 2026-12-29. The other end was DigitalOcean's storage service in each place, not a server like ours.

| Place | Middle | Slowest |
|---|---|---|
| Bangalore | 40 ms | 53 ms |
| Singapore | 47 ms | 68 ms |
| Frankfurt | 135 ms | 155 ms |

One frame is under way at a time, so this is added to every frame. At 40 ms a server that needs 60 ms for a frame gives about 10 frames a second; from Frankfurt it would give about 5. **Singapore is almost as
good as Bangalore**, so Hetzner there is a real alternative when it is available.

## Recommendation

**DigitalOcean in Bangalore, 2 vCPU and 4 GB, starting with the $24 shared plan.** It runs the tested Compose file unchanged, is
the closest listed place to Sri Lanka, has a fixed price, and lets us move to the $42 plan by resizing.

The weak point is the shared processor. Nobody can promise its speed, and RoadLens must reach 5 frames a second on it
(NFR-PER-04). So rent it for an hour first, for about $0.04, and run `scripts/benchmark_container.py` there. If one session does not
reach 12 frames a second, the rate below which fast vehicles are missed in our simulation, take the $42 plan. A processor
rented from anyone will be slower than this computer's.

**A GPU is not worth it for this demo.** Two visitors at a time fit on a processor, and GPU servers cost many times more. It becomes
interesting beyond about four live sessions at once.

## Sources

- DigitalOcean: [prices](https://www.digitalocean.com/pricing/droplets), [details](https://docs.digitalocean.com/products/droplets/details/pricing/)
- Hetzner: [shared](https://www.hetzner.com/cloud/cost-optimized), [regular](https://www.hetzner.com/cloud/regular-performance)
- Render: [prices](https://render.com/pricing.md), [WebSocket](https://render.com/docs/websocket.md), [places](https://render.com/docs/regions)
- Fly.io: [prices](https://docs.fly.io/about/pricing)
- Google Cloud Run: [prices](https://cloud.google.com/run/pricing), [WebSocket](https://docs.cloud.google.com/run/docs/triggering/websockets)
