# Devices and browsers

State on 2026-12-29. **No physical phone or tablet has been tried.** Tests with a simulated camera, or with a browser that pretends to be a phone, do not count as one.

| Device | Browser | State | What was seen |
|---|---|---|---|
| Laptop, Windows 11, its own camera | Chrome | PASS | Phase 05: live camera, first result within 2 s, camera off after Stop ([record](evidence/phase-05-real-camera.json)) |
| Linux computer on GitHub | Chromium | PASS, **simulated camera** | All browser tests |
| Linux computer on GitHub | Firefox | PASS, **simulated camera** | Main paths only |
| Linux computer on GitHub | Playwright's WebKit | PASS, **simulated camera** | Main paths only. **This is not Safari** |
| Android phone | Chrome | **UNVALIDATED** | No device |
| iPhone | Safari | **UNVALIDATED** | No device. The greatest risk: camera, page in the background, and turning the phone |
| Mac | Safari | **UNVALIDATED** | No device |
| Tablet | Any | **UNVALIDATED** | No device |

## Trying a phone

A browser allows the camera only over HTTPS or on `localhost`. Never open this computer to the internet for a test.

- **Android, possible now, with a USB cable:** start the containers, turn on USB debugging on the phone, and run `adb reverse tcp:8080 tcp:8080` (part of Android's platform tools). Then open `http://localhost:8080` in
  Chrome **on the phone**. It reaches this computer through the cable, so it shows nothing about Wi-Fi or mobile networks. *This way has not been tried yet.*
- **iPhone:** needs a server with a real certificate, so it waits for hosting.

Copy the table for each phone, and write down the model, system version and browser version.

| # | Do | Right when | Android | iPhone |
|---|---|---|---|---|
| 1 | Open the page | Nothing is cut off, no sideways scrolling | | |
| 2 | **Start camera**, allow it | Picture and "Live" within a few seconds; the rear camera is used | | |
| 3 | Refuse the camera instead | A message explains how to allow it | | |
| 4 | Point it at vehicles | Boxes sit on the vehicles. Note frames a second and delay | | |
| 5 | Turn the phone sideways while live | Picture, boxes and line still fit | | |
| 6 | Draw a line with a finger, name both directions | The line stays where it was drawn | | |
| 7 | Let vehicles cross both ways | Count by hand as well, and note both numbers | | |
| 8 | Change to the front camera and back | The picture changes, the session goes on | | |
| 9 | Lock the phone for 10 s, then unlock | It goes on or says why not. No old picture shown as live | | |
| 10 | Wi-Fi off for 5 s, then on | It connects again by itself, and the counts are kept | | |
| 11 | Mobile data instead of Wi-Fi (only with a public address) | Note frames a second and delay | | |
| 12 | **Stop**, then close the page | The phone's camera sign goes off | | |
| 13 | **Video file**, use the sample, then a video from the phone | Counts appear; note the video format | | |
| 14 | **History**, export | The file opens on the phone | | |
| 15 | 10 minutes without a break | Note battery, heat, and frames a second at the end | | |

A wrong count is a result too: write it down and change nothing.
