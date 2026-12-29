# Model and data licensing

Engineering notes, not legal advice.

| Item | Licence | Effect |
|---|---|---|
| Ultralytics code and YOLO26n weights | AGPL-3.0, or a paid Enterprise licence | If the public can use RoadLens over a network, its complete source must be offered to them under AGPL-3.0 |
| COCO (YOLO26n training data) | Annotations CC BY 4.0; images keep their Flickr terms | We do not redistribute COCO |
| `bus.jpg` test photo | Ships inside the Ultralytics package | Read from the installed package, not copied here |
| 6 test photos from Wikimedia Commons | CC0 or public domain. Titles, authors, links and checksums are in `backend/tests/samples.json` | Downloaded by `scripts/fetch_samples.py` into a Git-ignored folder; not redistributed. People and number plates are visible, so do not publish them or their results as pictures |
| 5 road clips from Wikimedia Commons | Public domain (1), CC0 (3), CC BY-SA 4.0 (1, *vestfold*, by PeterFisk). Titles, authors, links and checksums are in `ml/evaluation/clips.json` | Downloaded by `scripts/fetch_samples.py --clips` into a Git-ignored folder; never committed or published. A published still or edit of *vestfold* would need credit and the same licence |

**Runtime dependencies** were checked from package metadata on 2026-12-28. Python: MIT, BSD, Apache-2.0,
PSF, MPL-2.0, MIT-CMU and AGPL-3.0 (Ultralytics). Frontend: MIT, Apache-2.0, ISC, BSD, 0BSD, LGPL-3.0
(libvips, through Next.js) and CC BY 4.0 (browser support data). None conflicts with AGPL-3.0.
Phase 07 added SQLAlchemy, Alembic and Mako (MIT), psycopg and its binary package (LGPL-3.0-only, used unmodified as a library) and tzdata
(Apache-2.0), checked from package metadata on 2026-12-29. The PostgreSQL server is a separate program under the PostgreSQL Licence.
`frontend/src/app/shadcn.css` and `components/ui/` are copied from shadcn (MIT). The Geist font is under
the SIL Open Font License.

**RoadLens licence:** `AGPL-3.0-only`, chosen by the owner on 2026-12-28. The full text is in
[LICENSE](../LICENSE). Before public release, the source must be public and the site must link to the
version it runs (FR-DEM-03). New dependencies must be compatible with AGPL-3.0.

Footage and datasets are git-ignored. Record the source and licence here before using any.
