# Reading files from a real CVAT

**PASS for the file formats**, with CVAT 2.87.0 on 2026-12-30 ([record](../evidence/phase-12-cvat.json)). Phase 11 had only followed CVAT's documentation.

**What this is not:** a script put the boxes at known places in our own CC0 sample clip. No person labelled anything, so this says nothing about labelling quality or accuracy.

| Checked | Result |
|---|---|
| Boxes, "CVAT for images 1.1" | Nine names (seven types, `ignore`, `private`), corners, hidden and cut marks, picture names, a picture without vehicles: all as entered |
| Tracks, "CVAT for video 1.1" | Corners between two marked pictures, one number for one vehicle also after it was hidden: all as entered |
| Picture numbers | The same as in the video, also when a task starts at picture 10. CVAT's picture n is the evaluation's picture n, on six pictures compared |
| Exported, imported into a new task, exported again | The same |
| Largest difference of a corner | 0.0 pixels |

**Refused with a clear message.** The first four were made in CVAT itself. Until this phase, the first three were read wrongly without a word:

| File | Why it matters |
|---|---|
| A turned box | The turn was ignored, so the box was in the wrong place |
| A polygon, or any other shape | It was skipped, so a vehicle went missing |
| Tracks from a task that leaves pictures out | Pictures without labels would have looked like pictures without vehicles, and every detection there like a mistake |
| Boxes exported as tracks, or tracks as boxes | It would have looked like an empty file |

**Not tried:** drawing by hand on CVAT's website, other versions of CVAT, and tasks shared out over several jobs.

## Repeating it

In `backend/`. It needs about 4 GB of disk for the images, and 1 GB of memory. It listens on this computer only, and the last command deletes its data.

```powershell
docker compose -f ../ml/tools/cvat-check.yml up -d
```

```powershell
uv run --with cvat-sdk==2.87.0 python ../scripts/check_cvat.py --output my-cvat.json
```

```powershell
docker compose -f ../ml/tools/cvat-check.yml down --volumes
```

Repeat it before labelling with another version. For labelling itself, install the whole of CVAT with [its own guide](https://docs.cvat.ai/docs/administration/basics/installation/).
