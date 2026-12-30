# FFmpeg container dependency pin

**Status:** pinned for CI/runtime-image evaluation; legal and security review required before distribution or deployment.

- Distributor: FFmpeg-Builds project (formerly BtbN FFmpeg Builds).
- Release tag: `autobuild-2026-12-30-12-43`.
- Build identifier: `N-131207-gda8c815cd5`.
- Selected artifact: `ffmpeg-N-131207-gda8c815cd5-linux64-lgpl.tar.xz`.
- Variant: upstream release page labels this as the LGPL static build; the GPL artifact is not selected.
- SHA-256: `b024b47b43278a461f17012cc539702bd69ecc597001033ecb839f05ea3eafed`.
- Release page: https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-30-12-43
- Container base: AWS Lambda Python 3.12 (Amazon Linux 2023).
- Architecture: Linux x86_64.

The Docker build verifies the archive SHA-256 before extraction and retains the distribution's license/build files under `/usr/share/licenses/ffmpeg`.

## Required review before deployment

1. Confirm the archive checksum against the upstream release's `checksums.sha256` asset.
2. Inspect the actual FFmpeg configure flags and included codecs; verify no GPL/nonfree libraries are enabled in the selected LGPL build.
3. Review LGPL obligations for distributing the static executable in a container image, including source availability and relinking/replacement requirements.
4. Record the corresponding FFmpeg source revision, build scripts, notices and patch/update process in the product's third-party software inventory.
5. Rebuild promptly when security advisories or upstream fixes affect the pinned version.

Do not treat the LGPL label alone as a completed legal review. The runtime image is not production-approved until the obligations and codec coverage are reviewed.
