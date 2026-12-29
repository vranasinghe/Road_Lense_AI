# Privacy

Design commitments. The live camera path, counting and uploads are built; long-term storage is not. This is not legal advice. Road
footage can contain faces and number plates, so rules on filming depend on the country.

## What happens to data

| Data | Purpose | Kept where | Deleted |
|---|---|---|---|
| Camera frames | Detection | Server memory | When the result is sent |
| Image sent to `/detections` | Detection, for development | Server memory | When the result is sent (**built and tested**) |
| Uploaded video | Analysis | Temporary private file under a random name; the original name is never sent | As soon as analysis finishes, fails or is cancelled; also when the server starts or stops; 1 hour at most (**built and tested**) |
| Boxes and temporary IDs | Drawing and counting | Memory | When the session ends |
| Small grey copy of a frame, 240 rows | Noticing camera movement | Server memory, one or two per session | Replaced about once a minute; when the session ends (**built and tested**) |
| Traffic conditions and alerts | Display | Server memory. They contain no vehicle ID or position | With the session |
| Minute totals and settings | History and export | Server memory now; PostgreSQL from Phase 07 | On request, on a server restart, or after 30 days |
| Workspace token | Access | Browser; only its hash on the server | With the workspace |
| IP address | Rate limiting | Memory; the host may keep its own logs | Not written to application logs |

## Commitments

1. The camera starts only after a user action, and a visible indicator shows while frames are sent
   (**built and tested**).
2. The interface says that frames are sent to a server for analysis. It does not claim processing
   stays on the device.
3. Microphone access is never requested (**built and tested**).
4. No face, number plate or identity recognition. Track IDs are temporary and never stored. The counter forgets an ID
   10 s after the vehicle was last seen, and all of them when the session ends. Crossing events and totals
   contain no ID (**built and tested**). An event's number says only its place in the count.
5. Location is never requested. Session names are free text, so the form asks users not to enter
   personal details.
6. Footage is not used for training. Collecting evaluation data is a separate, deliberate process.
7. Ultralytics telemetry is off (**built and tested**).

## Evaluation footage

Use footage we recorded lawfully or whose licence allows this use. Keep it out of Git, limit access,
blur faces and plates in anything published, and record its source in
[LICENSING.md](LICENSING.md).

Five public clips are used so far. They show number plates and some faces, so they stay in the Git-ignored `data/`
folder. Only times, directions and vehicle types taken from them are committed.

## Gaps to close before public release

- Client addresses are no longer logged when the server runs with `python -m app`, which a test
  checks. Starting it through the `uvicorn` command instead would log them again.
- Write a visitor-facing privacy notice naming the chosen hosts and their log retention.
- Turn off the image endpoint (`ROADLENS_IMAGE_ENDPOINT=false`) on a public server.
- Deleting a file does not overwrite the disk. Use encrypted storage on the host.
- Test the rules for stored totals once the database exists.
