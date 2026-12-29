# Filming Sri Lankan roads for the evaluation

How to collect the footage that RoadLens needs, without harming anyone's privacy. **Nothing has been filmed yet.** What is measured with it: [EVALUATION_PLAN.md](EVALUATION_PLAN.md).

## 1. Before filming

**The project owner does all of this. No footage is used without it.**

| What | How |
|---|---|
| Place | Written permission from whoever owns the building, bridge or land where the camera stands. For a public road, ask the local authority or police station in writing, and carry the answer |
| University | Ask the supervisor, in writing, whether the ethics committee must approve it. People can be seen, so assume yes until told otherwise |
| Data protection | Write down purpose, what is filmed, who sees it, how it is protected and when it is deleted. See below |
| Drone | Not planned. It would need its own permission |

**The law.** This is a reading of the text, not legal advice; ask the university.

- [Personal Data Protection Act No. 9 of 2022](https://www.parliament.lk/uploads/acts/gbills/english/6242.pdf): section 24 asks for a data protection impact assessment before "systematic monitoring of publicly accessible areas". Sections on purpose
  and storage allow further use for scientific research, under safeguards. Purely personal use is outside the Act, but a published university project should not rely on that.
- Two reports say that Part I (processing) and Part III (duties of those who process) apply **from 1 January 2027**: [The Morning](https://www.themorning.lk/articles/PhpuUcbXhyWGjLWrhoGD), [Recording Law](https://www.recordinglaw.com/world-laws/world-data-privacy-laws/sri-lanka-data-privacy-laws/).
  The gazette itself was not read. The Act was changed by No. 22 of 2025, whose text could not be opened, so section 24 may read differently now.

**Do not film** homes, schools, hospitals, places of worship, checkpoints, military or police sites, accidents, or people waiting close to the camera. Never use recordings from someone else's CCTV without written permission from its operator.

## 2. Choosing places

- **At least 3 places for the test, and better 10.** Different kinds: a main road in a city, a junction with queues, a road outside the city. Two views of one junction are one place.
- Three places can show that something is wrong. Their interval looks more exact than it is; a trustworthy one needs about 10, and [approving a model](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30) needs at least 10.
- For training or tuning, further places are needed, never the test ones.
- Places with many of the rare types: near bus stands (buses), markets (small lorries, bicycles), schools at a distance (vans).

| Type | Wanted in the test set | Why it needs care |
|---|---|---|
| Three-wheeler | 100 or more, **with red, blue, green, yellow and black noted** | The trained models find fewer when the colour changes ([error analysis](evaluation/ERROR_ANALYSIS.md)) |
| Van | 100 or more, **of which at least 50 small ones** (Every, Omni) | Small vans are mostly called cars |
| Bus, bicycle | 100 or more each | Rare: film more hours, do not take more pictures of the same ones |
| Car, motorcycle, truck | 100 or more each | Usually reached by themselves |

## 3. Filming

| | Setting |
|---|---|
| Position | 4 to 8 m high if possible (footbridge, first floor), at least above head height, at the side of the road, looking along it at an angle. The road fills most of the picture |
| Stability | Tripod or clamp. Digital zoom and stabilisation **off**. Do not touch it while it records |
| Picture | 1920x1080, or at least 1280x720, wide, never upright |
| Speed | 25 or 30 pictures a second, constant if the camera offers it |
| Exposure and focus | Locked once, if the camera allows it |
| Sound | Off, or removed at once: voices are personal data that nobody needs |
| Length | At least 15 minutes for each place and condition. 1 minute is the least that the tools accept without a warning |
| Location data | Off in the camera |

**Conditions**, each from more than one place in the end:

| Condition | First weekend | Full test |
|---|---|---|
| Day, dry | 3 places, 15 minutes each | 10 places |
| Sparse, normal and dense traffic, with queues | What there is | Each at 3 places or more |
| Dusk | No. **Needed soon after:** the same 3 places, 15 minutes each, for the pilot and the counting requirement | 3 places or more |
| Night | No | 3 places or more |
| Rain | No | 3 places or more. Protect the camera, and stop if it is unsafe |

The intended use is daylight. Night and rain are reported apart and never mixed into one average.

**Safety:** two people, never in the road or on a railway, visible clothing. Stop when anyone objects. Put up a small notice with purpose, contact and deletion date.

## 4. After filming, on the same day

1. Copy the video to `data/recordings/raw/` on one computer with an encrypted disk (BitLocker, or Device encryption on Windows Home). Git ignores this folder. **Check that the folder is not inside OneDrive or another synced folder.**
2. Delete it from the phone and from the phone's cloud backup.
3. Put the permission letter and the exact place into `data/recordings/private/`, under a code such as `PERMIT-01`. Name the file after the code (`PERMIT-01.pdf`): without it, nothing can be frozen.
4. Register the recording. Copy the example, change it, and run:

   ```powershell
   python ml/datasets/recordings.py add data/recordings/raw/lk-p01-a.mp4 --details details.json
   ```

   ```json
   {"id": "lk-p01-a", "place": "lk-p01", "place_type": "city main road, two lanes each way",
    "source": "filmed for RoadLens", "licence": "not published",
    "permission": "written", "permission_code": "PERMIT-01",
    "recorded_on": "2027-01-16", "light": "day", "weather": "dry",
    "camera": "phone on a tripod, about 5 m high", "facing": "front", "delete_raw_by": "2027-07-31",
    "lines": [[[0.1, 0.6], [0.9, 0.6]]]}
   ```

   `facing` says which side of most vehicles is seen: `front`, `rear`, `side` or `mixed`. The tool measures size, speed, length, movement of the camera and checksum itself, and warns about unreadable parts, repeated pictures and a camera that moved. The register is public, so it refuses coordinates, telephone numbers and e-mail addresses.
5. When all first places are registered, give them their split, **before anyone labels**:

   ```powershell
   python ml/datasets/recordings.py assign
   ```

## 5. Privacy

- Pictures for the labellers have every readable face and number plate blurred first ([steps](ANNOTATION.md#order-of-work)). The blur cannot be undone.
- Only the owner sees the raw video. The two people who mark crossings and tracks need it too: ask them to sign that they keep no copy, or let them work at the owner's computer.
- Nothing is uploaded, not even to a labelling website. The tools run on the computer.
- **Deleting:** raw video by the date in the register, at the latest six months after the final measurement. `recordings.py check` reports a video that is overdue. Blurred pictures and labels may stay for the time the university asks for, for repeating the result.
- After the raw video is deleted, counting and tracking cannot be measured again. Detection can, from the pictures.
- Pictures are published only if the permission says so in writing, and then only blurred ones.

## First weekend

Three daytime places, 15 minutes each. Then label 300 vehicles in pictures and mark 300 crossings, each by two people. That gives a first answer on whether the default model is usable there.

**What it cannot do:** the [requirement for counting](SRS.md#6-evaluation-methodology) also asks for 6 clips and a second lighting condition, so return to the same three places at dusk. And it cannot approve a seven-type model, which needs 100 examples of each type.
