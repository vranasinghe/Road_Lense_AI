# Privacy

Design commitments. The live camera path, counting, uploads and saved history are built. This is not legal advice. Road
footage can contain faces and number plates, so rules on filming depend on the country.

## What happens to data

| Data | Purpose | Kept where | Deleted |
|---|---|---|---|
| Camera frames | Detection | Server memory | When the result is sent |
| Image sent to `/detections` | Detection, for development | Server memory | When the result is sent (**built and tested**) |
| Uploaded video | Analysis | Temporary private file under a random name; the original name is never sent | As soon as analysis finishes, fails or is cancelled; also when the server starts or stops; 1 hour at most (**built and tested**) |
| Boxes | Drawing and counting | Memory | When the session ends |
| Temporary vehicle IDs | Tracking; linking a crossing to its track while a session runs | Memory, and PostgreSQL while the session runs | Erased when the session ends, or at the next server start after a crash (**built and tested**) |
| Small grey copy of a frame, 240 rows | Noticing camera movement | Server memory, one or two per session | Replaced about once a minute; when the session ends (**built and tested**) |
| Crossing events: time, line, direction, vehicle type | History | PostgreSQL | On request, or 30 days after the session ended (**built and tested**) |
| Minute totals, congestion, alerts, session name and settings | History and export | PostgreSQL | As above |
| Workspace token | Access | Browser; only its hash on the server | With the workspace |
| IP address | Limits for each visitor | Memory, as a code made with a key that changes at every start | After a few minutes without a request. Not in any log of RoadLens (**built and tested**); the host may keep its own |
| Backups | Recovery | On the server | After 14 days. They hold no pictures and no temporary vehicle IDs (**built and tested**) |

## Commitments

1. The camera starts only after a user action, and a visible indicator shows while frames are sent
   (**built and tested**).
2. The interface says that frames are sent to a server for analysis. It does not claim processing
   stays on the device.
3. Microphone access is never requested (**built and tested**).
4. No face, number plate or identity recognition. Track IDs are temporary. The counter forgets an ID
   10 s after the vehicle was last seen. A saved event holds one only while its session runs; it is erased when the
   session ends, and is never shown or exported (**built and tested**). An event's number says only its place in the count.
5. Location is never requested. Session names are free text, so the form asks users not to enter
   personal details.
6. Visitors' footage is never used for training. Training data comes only from the sources approved in [DATASETS.md](DATASETS.md), and any
   new filming needs written permission, with faces and plates blurred before it is shared.
7. Ultralytics telemetry is off (**built and tested**).

## Evaluation footage

Use footage we recorded lawfully or whose licence allows this use. Keep it out of Git, limit access,
blur faces and plates in anything published, and record its source in
[LICENSING.md](LICENSING.md).

One of them, *berlin-1* (CC0), was reduced to 640x360 without sound as the sample video. In 14 checked frames no plate or face is readable.
The rest of this section is about the originals. Five public clips are used so far. They show number plates and some faces, so they stay in the Git-ignored `data/`
folder. Only times, directions and vehicle types taken from them are committed.

## Gaps to close before public release

- Name the chosen host and how long it keeps logs in the visitors' privacy text on the About page.
- A restored backup brings back sessions that were deleted after it was made. [DEPLOYMENT.md](DEPLOYMENT.md#backup-and-restore) says what to do.
- Deleting a file does not overwrite the disk. Use encrypted storage on the host.
- If the host makes copies of the whole server, those keep deleted data too. Choose and state their retention.
- A saved event has an exact time. Someone who already knows when a particular vehicle passed could recognise its row, so do not publish
  events; the CSV holds only totals by interval.
