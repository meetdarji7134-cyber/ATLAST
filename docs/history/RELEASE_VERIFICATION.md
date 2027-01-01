# ATLAS V3 release verification

| Archive | Contents |
| --- | --- |
| `ATLAS-V3-Complete.zip` | Executable launcher, full local source, migrations, test and release documentation, baseline comparison image, current screenshots, sanitized portfolio data, and the preserved baseline reference assets. |
| `ATLAS-V3-GitHub-Ready.zip` | The same application, source, renderers, verification scripts, current screenshots and baseline comparison image. Legacy slide, video and PDF exports are omitted. |

Both archives use an `atlas-v3/` root. They were extracted into fresh disposable directories and checked for the executable launcher, required docs, package paths, and absence of local databases, model weights, credentials and caches. The default launcher created a new SQLite database and served the V3 UI and classic workspace offline. The API confirmed 22 replay events, ten domains, six models, all six cities and the exact-zero shelter result.

The retained presentation SHA-256 digests are:

| Path | SHA-256 |
| --- | --- |
| `portfolio/index.html` | `a362b8ea27df8285202ccc69dcc825758d7ae84bc8a85ffa05b3479975b1b653` |
| `story.template` | `415e2c05fd926f8ab4cb09175a0f7c641d19353aeec3ff0363ce11a97dd75fdf` |
| `build_story.py` | `84379b2f17b5cda522593ad9eb5ac03c3c4fbf3e414ffa077584d4a6f91716ae` |

The V2 archive was independently checked before changes. The V3 sources retain a reversible local baseline checkpoint. Both V3 releases are local deliverables.

## Repeat the checks

```sh
./ATLAS.command
python3 -B -m unittest discover
python3 -B portfolio_export.py --verify portfolio-data
```

Use the Python virtual environment with the pinned `requirements-dev.txt` packages for `smoke_v3.py`, `smoke_v3_scope.py`, and `v3_geo_smoke.py`. These scripts launch Chrome and disposable, loopback-only apps. [Test report](TEST_REPORT.md) · [Runtime measurements](../evaluation/PERFORMANCE_REPORT.md)
