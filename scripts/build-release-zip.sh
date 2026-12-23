#!/usr/bin/env bash
# Build the manual-install archive from HEAD. Only --publish pushes a tag
# and creates a GitHub release. A supplied tag must match the manifests.
set -euo pipefail

PUBLISH=false
if [[ "${1:-}" == "--publish" ]]; then
  PUBLISH=true
  shift
fi
if (( $# > 1 )); then
  echo "usage: $0 [--publish] [vX.Y.Z]" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"
COMMIT="$(git --no-optional-locks rev-parse HEAD)"
SNAPSHOT="$(mktemp -d "${TMPDIR:-/tmp}/hermetiq-release.XXXXXXXX")"
trap 'rm -rf -- "$SNAPSHOT"' EXIT

# Read the version and both skill trees from the same commit that will be
# tagged. Local manifest edits and untracked files cannot enter the archive.
PATHS=(.claude-plugin .cursor-plugin plugins/hermetiq marketplace)
SYMLINKS="$(git --no-optional-locks ls-tree -r "$COMMIT" -- "${PATHS[@]}" \
  | awk '$1 == "120000" {print $0}')"
if [[ -n "$SYMLINKS" ]]; then
  echo "error: release files must not contain tracked symlinks:" >&2
  echo "$SYMLINKS" >&2
  exit 1
fi
git --no-optional-locks archive --format=tar "$COMMIT" -- "${PATHS[@]}" \
  | tar -x -C "$SNAPSHOT"
VERSION="$(python3 "$SCRIPT_DIR/check-plugin-version.py" --release-tag "$SNAPSHOT")"
if (( $# )) && [[ "$1" != "$VERSION" ]]; then
  echo "error: the only valid release tag for these manifests is $VERSION" >&2
  exit 1
fi
python3 "$SCRIPT_DIR/check-skill-source.py" --root "$SNAPSHOT"

TMP_ROOT="$REPO_ROOT/tmp"
STAGE_DIR="$TMP_ROOT/release-$VERSION"
ZIP_NAME="hermetiq-ai-plugin-$VERSION.zip"
ARCHIVE="$STAGE_DIR/$ZIP_NAME"
if [[ -L "$TMP_ROOT" ]]; then
  echo "error: refusing to use path because tmp root is a symlink: $TMP_ROOT" >&2
  exit 1
fi
if [[ -L "$STAGE_DIR" ]]; then
  echo "error: refusing to use path because stage path is a symlink: $STAGE_DIR" >&2
  exit 1
fi
if [[ -L "$ARCHIVE" || -d "$ARCHIVE" ]]; then
  echo "error: expected a regular archive path: $ARCHIVE" >&2
  exit 1
fi

# Always start a fresh ZIP so files removed from a prior build cannot linger.
(
  cd "$SNAPSHOT/plugins/hermetiq/skills"
  zip -q "$SNAPSHOT/$ZIP_NAME" hermetiq/SKILL.md hermetiq/references/*.md
)
mkdir -p "$STAGE_DIR"
mv "$SNAPSHOT/$ZIP_NAME" "$ARCHIVE"
echo "Built $ARCHIVE from $COMMIT"
unzip -l "$ARCHIVE"

if [[ "$PUBLISH" == true ]]; then
  # A non-forced push refuses to move a tag already pointing elsewhere.
  git push origin "$COMMIT:refs/tags/$VERSION"
  gh release create "$VERSION" "$ARCHIVE" --verify-tag --generate-notes
fi
