# Changelog

Versions follow [Semantic Versioning](https://semver.org). Nothing has been released to the public yet.

## Not yet in a version

**Added**

- Tools for measuring RoadLens on Sri Lankan roads: register of recordings, blurring, comparison of two labellers, detection, counting and tracking scores. The application itself did not change
- A check of those tools with files from a real CVAT, a speed comparison of the three models, and a check that copies of the trained models can be restored

**Changed**

- The approval rule "every type usable" is measured on the Sri Lankan test set. Its limits are the same, and no model is approved
- A trained model is compared with the default on Sri Lankan pictures from at least 10 places, no longer on Indian ones. The first 10 filmed places are therefore the test set. The limits are the same
- A model is approved only when every rule passes **and** the owner has agreed. Earlier decisions are kept

**Fixed, in the evaluation tools**

- One road under two test codes was not noticed
- Turned boxes, polygons, missing pictures and tracks with left-out pictures were read wrongly without a message

## 0.10.0, not released

**Added**

- Deleted sessions stay deleted when a backup is restored
- Encrypted copies of backups away from the server, monitoring with alerts, and a script that prepares a server
- A key for testers, so that a server can be tried before it opens to everyone
- The About page names who hosts the server, and production requires it

**Changed**

- `deploy.sh` needs 6 GB of free disk, and can go back across a change of the database

**Database:** migration `0003_deletions` adds one table. `deploy.sh` undoes it when going back to an earlier commit.

## 0.9.0, not released

**Added**

- Containers for the website, server and database, started with one command
- `testing` and `production` modes that refuse unsafe settings, including unapproved models
- Limits for each visitor, a time limit for camera sessions, and "busy" when memory runs low
- Backup and restore, deployment and rollback scripts
- An About page with the running version, the model's limits, and links to its source and licences
- A sample video, for visitors without a camera
- Leaving the page always frees the place at once; about one time in 50 it was held for 30 seconds
- Metrics for operators, checks on GitHub, and tests in Firefox and WebKit

**Changed**

- Pages allow only scripts whose checksum is known
- `opencv-python-headless` replaces `opencv-python`

## 0.1 to 0.8

Development phases, described in [docs/phases](docs/phases/).
