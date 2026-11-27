# Release packaging

This directory builds the public prerelease assets and runs the offline gates.
Nothing here touches a camera.

```sh
# Full checks and archives. Use a Python with rawpy, capstone, pyelftools and
# unicorn (and gcc for the helper host tests):
../sony-a7cii-research-15fps-audit/.venv/bin/python -B release/build_release.py --check
../sony-a7cii-research-15fps-audit/.venv/bin/python -B release/build_release.py --build

# Gate subset that needs only the standard library and gcc. This is a private
# check; --build refuses to write a public archive with skipped gates unless
# you pass --allow-skips.
python3 -B release/build_release.py --check --skip-emulator
```

`--build` requires a clean working tree because both archives come from
`git archive HEAD`, and it refuses to write if any gate was skipped. It writes
the artifacts to temporary names, verifies them, then replaces the previous
`dist` in one pass; a failed build leaves the previous `SHA256SUMS` consistent.
It writes:

```
release/dist/
  afterimage-a7c2-<VERSION>-payload.zip   runtime kit, no APK or virtualenvs
  afterimage-a7c2-<VERSION>-source.zip    everything tracked at HEAD
  SHA256SUMS                              the two archives
  PAYLOAD_CONTENTS.txt                    the payload file list
  RELEASE_NOTES.md                        the committed notes plus the hashes
```

The payload zip is deterministic: sorted file list, fixed timestamps, fixed
modes. The source zip is `git archive` of the release commit, so tag and build
from the same commit.

## Publish (maintainer)

```sh
git tag -a "v$(cat VERSION)" -m "Afterimage $(cat VERSION) (experimental)"
git push origin "v$(cat VERSION)"
gh release create "v$(cat VERSION)" --prerelease \
  --title "Afterimage v$(cat VERSION) — experimental" \
  --notes-file release/dist/RELEASE_NOTES.md \
  release/dist/afterimage-a7c2-*-payload.zip \
  release/dist/afterimage-a7c2-*-source.zip \
  release/dist/SHA256SUMS
```

The first release is intentionally a GitHub prerelease. Do not remove the
`"deployable": false` flag or the read-only level 34 gate from burst15 without a
hardware trial that changes the evidence.
