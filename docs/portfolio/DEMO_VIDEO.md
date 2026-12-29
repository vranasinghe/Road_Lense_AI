# Demonstration video: script

About 8 minutes. Record the real application; never speed up a counting scene without saying so on screen. **Nothing is recorded yet.**

## Before recording

- Start it with `docker compose up --build --wait` and open <http://localhost:8080>. Run one analysis first, so that the history is not empty.
- Use the sample video, which is CC0. For the live part, film a road from a fixed place off the road, with permission where it is needed. If faces or number plates can be read, blur them or show the laptop from a distance.
- 1920x1080, browser at 100%, notifications off, no other tabs. Do not show `.env`, tokens or e-mail.
- Read the numbers from the screen. If a count is wrong in the recording, keep it and say so.

## Scenes

| Time | On screen | Say |
|---|---|---|
| 0:00 The problem | A busy road, then the title | "Counting traffic by hand is slow, and fixed sensors are expensive. So most junctions are never measured. RoadLens asks how far an ordinary camera can go." |
| 0:35 Overview | Live page, then Video file, History, About | "It runs in the browser. It finds vehicles, follows them, and counts them by type and direction. It needs no account and stores no footage." |
| 1:05 Live detection | Press **Start camera**, allow it, point at traffic | "Each frame goes to the server, and the boxes come back on exactly that frame. The numbers here show the frame rate and delay at this moment." |
| 1:45 Tracking | Follow one vehicle with its number | "The number is temporary. It keeps the same vehicle from being counted twice, and is forgotten seconds after the vehicle leaves. It is not a number plate." |
| 2:15 Counting line | Draw a line, name both directions | "I draw a line where vehicles are fully visible. Each side has its own direction." |
| 2:45 Directions | Let several vehicles cross both ways; show an ignored region | "A vehicle counts once when its path has clearly crossed. Wavering on the line does not count again." |
| 3:20 Upload | **Video file**, use the sample, draw a line, **Analyse** | "A video is analysed by its own timestamps, so a slow computer gives the same count. The file is deleted when the analysis ends." |
| 4:00 Analytics | Flow, congestion with reasons, quality warnings, alerts | "Congestion is an estimate and shows its reasons. It has not been validated, and the page says that too." |
| 4:35 History | History page, change the interval, export, open the CSV | "The history separates 'no vehicles' from 'nothing was observed'. The CSV has the same totals as the screen." |
| 5:10 Models | The table in the README | "I trained two detectors on Indian traffic pictures. On 819 test pictures the standard model scores 0.451, mine 0.768 and 0.811. I still do not use them. My rules, written before training, ask for evidence from Sri Lanka, and I do not have it." |
| 6:00 Architecture | The diagram in the README | "Caddy serves the pages and HTTPS. One Python process holds the model and the sessions. PostgreSQL gets totals, never pictures." |
| 6:30 Engineering | `docker compose up`, then the GitHub Actions page | "One command starts it. Every change runs over a thousand tests in three browser engines, and tests the running containers: a killed server, a lost database, a restored backup." |
| 7:10 Limits | About page, "How far to trust it" | "Accuracy in Sri Lanka, at night and in rain is unknown. Congestion and speed are untested. This is a student project, not a measuring instrument." |
| 7:35 What is next | The same page | "Next: footage from at least three Sri Lankan roads, with permission, labelled and checked by two people. Only then can a trained model replace the standard one." |
| 7:55 End | Repository address, credits | "The source is open under the AGPL." |

**Credits on the last screen:** sample video by LarsMueller, CC0. UVH-26 dataset, Indian Institute of Science, CC BY 4.0. YOLO26, Ultralytics, AGPL-3.0.

## Before publishing

- Every spoken number still matches [CASE_STUDY.md](CASE_STUDY.md) and the screen
- No readable face, number plate, home address or private notification
- The description links to the source, and does not promise a live demo unless there is one
