# 0011. Uploaded video: every frame, a separate decoder, and live first

Status: accepted, implemented. Replaces the plan of 10 frames per second.

**Context.** Video files are complex and come from strangers, and the decoder is native code. Files take minutes to
analyse, while live sessions need the same model at once.

**Decision.**

- OpenCV, already a dependency, decodes in a **separate process** that accepts only listed containers and codecs
  and only local files. Killing it is a reliable way to cancel, and a crash there does not reach the server.
- The file is written under a random name to a private folder and deleted when the work ends for any reason.
- **Every frame is analysed in order**, up to 30 per second of video, with the file's own frame times.
- One video at a time. While a camera is live, the worker pauses after each frame.
- Progress is read by polling once a second.

**Alternatives.** Decoding inside the server would be simpler, but a decoder crash would end every session. The
`ffmpeg` program gives the same isolation but is a large extra install. Ten frames per second is faster, but
matched 122 of 140 labelled crossings instead of 138. A job queue such as Celery needs another service.

**Consequences.** A CPU analyses a 30 FPS video at roughly 0.6 to 0.8 times real time, and slower beside a live
session. The decoder has no memory limit of its own until it runs in a container.
