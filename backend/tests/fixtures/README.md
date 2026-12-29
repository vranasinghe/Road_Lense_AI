SYNTHETIC. FFmpeg test patterns, 128x96, made for these tests. They show no road and no people.

| File | Contents | Made with |
|---|---|---|
| `variable-rate.mp4` | H.264, 30 frames in the first second, then 10 | `testsrc=s=128x96:r=30:d=2`, `select='lt(n,30)+not(mod(n,3))'`, `-fps_mode vfr -bf 2` |
| `rotated.mov` | The same, with a stored 90 degree rotation | `-display_rotation 90 -c copy` |
| `sixty.mp4` | H.264, 60 frames in one second | `testsrc=s=128x96:r=60:d=1` |
| `hevc.mp4` | H.265 | `testsrc=s=128x96:r=10:d=1`, `-c:v libx265 -tag:v hvc1` |
| `mpeg4.mp4` | A codec that is refused | `testsrc=s=128x96:r=10:d=1`, `-c:v mpeg4` |
