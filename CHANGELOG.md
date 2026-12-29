# Changelog

Versions follow [Semantic Versioning](https://semver.org). Nothing has been released to the public yet.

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

**Database:** no change since 0.8. The last migration is `0002_two_vehicle_classes`.

## 0.1 to 0.8

Development phases, described in [docs/phases](docs/phases/).
