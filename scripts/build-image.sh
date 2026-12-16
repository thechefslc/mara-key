#!/bin/sh
# Build the Mara Key container image (docs/CONTAINER.md). Needs docker with buildx; an arch other than this box's
# needs QEMU binfmt (docker run --privileged --rm tonistiigi/binfmt --install arm64).
#
#   sh scripts/build-image.sh [--platform P[,P]] [--tag NAME] [--load | --push | --out FILE.tar]
#
#   --platform  default: this box's arch; e.g. linux/amd64,linux/arm64 (with --push or --out)
#   --tag       default mara-key:dev (e.g. ghcr.io/thechefslc/mara-key:0.9.0)
#   --load      into this box's docker (the default; one platform only)
#   --push      to the registry in --tag (docker login first)
#   --out FILE  a tar to `docker load` elsewhere (one platform) or an OCI archive (more than one)
# Default art: ART_DIR = a folder holding SHA256SUMS + the release files (default art/build/release when it has a
# SHA256SUMS, as scripts/build-release-art.sh makes it), else downloaded from the release by scripts/get-art.py.
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
case "$(uname -m)" in aarch64|arm64) PLAT=linux/arm64 ;; armv7l) PLAT=linux/arm/v7 ;; *) PLAT=linux/amd64 ;; esac
TAG=mara-key:dev; MODE=load; OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --platform) PLAT=$2; shift ;;
    --tag) TAG=$2; shift ;;
    --load) MODE=load ;;
    --push) MODE=push ;;
    --out) MODE=out; OUT=$2; shift ;;
    *) echo "unknown option: $1 (see the top of scripts/build-image.sh)" >&2; exit 2 ;;
  esac
  shift
done
case "$PLAT" in *,*) [ "$MODE" = load ] && { echo "--load takes one platform: use --push or --out" >&2; exit 2; } ;; esac

STAGE="$SRC/container/default-art"
rm -rf "$STAGE"; mkdir -p "$STAGE"
ART=${ART_DIR:-}
[ -z "$ART" ] && [ -f "$SRC/art/build/release/SHA256SUMS" ] && ART="$SRC/art/build/release"
if [ -n "$ART" ]; then
  echo "default art from $ART"
  ART_URL="file://$(cd "$ART" && pwd)" python3 "$SRC/scripts/get-art.py" "$STAGE" >/dev/null
else
  echo "default art from the release"
  python3 "$SRC/scripts/get-art.py" "$STAGE" >/dev/null
fi
echo "default art: $(find "$STAGE" -type f | wc -l) files, $(du -sh "$STAGE" | cut -f1)"

VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/marakey/__init__.py")
case "$MODE" in
  load) OUTPUT="--load" ;;
  push) OUTPUT="--push" ;;
  out)  case "$PLAT" in *,*) OUTPUT="--output=type=oci,dest=$OUT" ;; *) OUTPUT="--output=type=docker,dest=$OUT" ;; esac ;;
esac
docker buildx build --platform "$PLAT" -f "$SRC/container/Dockerfile" -t "$TAG" \
  --label "org.opencontainers.image.title=Mara Key" --label "org.opencontainers.image.version=$VERSION" \
  --label "org.opencontainers.image.licenses=GPL-3.0-only" \
  --label "org.opencontainers.image.source=https://github.com/thechefslc/mara-key" \
  $OUTPUT "$SRC"
echo "built $TAG ($PLAT, version $VERSION)${OUT:+ -> $OUT}"
