# Model and data licensing

Engineering notes, not legal advice.

| Item | Licence | Effect |
|---|---|---|
| Ultralytics code, YOLO26n and YOLO26s weights | AGPL-3.0, or a paid Enterprise licence | If the public can use RoadLens over a network, its complete source must be offered to them under AGPL-3.0 |
| COCO (YOLO26 training data) | Annotations CC BY 4.0; images keep their Flickr terms | We do not redistribute COCO |
| `bus.jpg` test photo | Ships inside the Ultralytics package | Read from the installed package, not copied here |
| 6 test photos from Wikimedia Commons | CC0 or public domain. Titles, authors, links and checksums are in `backend/tests/samples.json` | Downloaded by `scripts/fetch_samples.py` into a Git-ignored folder; not redistributed. People and number plates are visible, so do not publish them or their results as pictures |
| Sample video `frontend/public/demo/road.webm` | CC0, from *berlin-1* by LarsMueller, Wikimedia Commons | Made smaller, sound removed. The owner approved publishing it |
| 5 road clips from Wikimedia Commons | Public domain (1), CC0 (3), CC BY-SA 4.0 (1, *vestfold*, by PeterFisk). Titles, authors, links and checksums are in `ml/evaluation/clips.json` | Downloaded by `scripts/fetch_samples.py --clips` into a Git-ignored folder; never committed or published, except the reduced sample above. A published still or edit of *vestfold* would need credit and the same licence |
| UVH-26, part of it | CC BY 4.0. A. Sharma et al., AIM group, Indian Institute of Science, [arXiv:2511.02563](https://arxiv.org/abs/2511.02563) | Used for training and testing. Credit and a note of changes are required wherever the pictures, or models trained on them, are shared. Kept in a Git-ignored folder |
| Models trained by RoadLens | AGPL-3.0, as they start from Ultralytics weights; with credit to UVH-26 | Not in Git and not published. Publishing one needs its [model card](MODEL_CARD.md) |

**Runtime dependencies** were checked from package metadata on 2026-12-28. Python: MIT, BSD, Apache-2.0,
PSF, MPL-2.0, MIT-CMU and AGPL-3.0 (Ultralytics). Frontend: MIT, Apache-2.0, ISC, BSD, 0BSD, LGPL-3.0
(libvips, through Next.js) and CC BY 4.0 (browser support data). None conflicts with AGPL-3.0.
Phase 07 added SQLAlchemy, Alembic and Mako (MIT), psycopg and its binary package (LGPL-3.0-only, used unmodified as a library) and tzdata
(Apache-2.0), checked from package metadata on 2026-12-29. The PostgreSQL server is a separate program under the PostgreSQL Licence.
`frontend/src/app/shadcn.css` and `components/ui/` are copied from shadcn (MIT). The Geist font is under
the SIL Open Font License.

**RoadLens licence:** `AGPL-3.0-only`, chosen by the owner on 2026-12-28. The full text is in
[LICENSE](../LICENSE). Every page links to the commit that it was built from, and shows the server's commit too if that differs (FR-DEM-03). Production refuses to start without a commit.
The link works once that commit is pushed to the public repository. New dependencies must be compatible with AGPL-3.0.

Footage and datasets are git-ignored. Record every source in `ml/datasets/sources.json` and here before using it. Refused sources, with reasons, are in [DATASETS.md](DATASETS.md). Phase 08 added no dependency.

**Phase 09** added `prometheus-client` (Apache-2.0) and changed OpenCV to its headless build (same licence). `scripts/check_licences.py` compares every Python and npm package with a reviewed
list in CI. New ones fail it until a person has read their licence.

**Container images** also contain Debian or Alpine packages, Python, Caddy (Apache-2.0) and, for the database, PostgreSQL, each under its own licence, with the texts of the Debian packages inside the image. The images are
built on the server and not handed out. **Before publishing an image** in a registry, someone must check the duties for its GPL packages.

**Open question for the owner:** whether a person who uses the site must also get the training data or scripts under the AGPL is debated. All our scripts are public and the default model is Ultralytics' own, so
little depends on it now. Ask a lawyer before any commercial use.
