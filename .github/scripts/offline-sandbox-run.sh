#!/usr/bin/env bash
# Run one target-controlled command inside the OS-enforced sandbox that
# cloudflare/security-audit-skill requires before any target code executes:
#
#   - no network: every namespace is unshared, including net (no loopback peers
#     outside this process tree);
#   - empty environment: --clearenv, then only the allowlisted values below;
#   - read-only target and toolchain: /target, /opt/go and /opt/gomodcache are
#     read-only binds; the command works on a copy in /work;
#   - scratch-only writes: /work and /tmp are size-capped tmpfs mounts that
#     disappear on exit; the host is never writable from inside;
#   - explicit limits: address space, processes, file size, open files, CPU
#     seconds, total tmpfs bytes, and wall clock.
#
# The only host file written is this wrapper's own size-capped capture of the
# command's output (<scratch>/<name>.log) and its exit status (<name>.exit).
# The target never sees the host scratch path.
#
# Linux with unprivileged user namespaces and bubblewrap only. Anywhere else
# this exits non-zero and the audit must not execute target code.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: sandbox-run.sh --target DIR --scratch DIR --name ID [options] -- CMD [ARG...]
  --copy REL         copy target-relative path REL into /work (repeatable;
                     "." copies the whole target)
  --copy-go-work     copy go.work, go.work.sum and every module it uses
  --overlay DIR      copy agent-authored harness files from DIR over /work
                     (DIR must be inside --scratch)
  --chdir REL        working directory relative to /work (default: .)
  --go               mount the Go toolchain the target selects, offline
  --bin FILE         mount one local executable (e.g. helm) read-only on PATH
                     (repeatable; a trusted host tool, never a target file)
  --timeout SEC      wall-clock limit (default 600)
  --mem BYTES        address-space limit (default 8589934592)
  --disk BYTES       /work tmpfs size and per-file limit (default 4294967296)
  --max-output BYTES captured output limit (default 1048576)
EOF
  exit 2
}

target= scratch= name= overlay= chdir=. use_go=0
timeout_s=600 mem=8589934592 disk=4294967296 max_out=1048576
copies=() copy_go_work=0 bins=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) target="$2"; shift 2 ;;
    --scratch) scratch="$2"; shift 2 ;;
    --name) name="$2"; shift 2 ;;
    --copy) copies+=("$2"); shift 2 ;;
    --copy-go-work) copy_go_work=1; shift ;;
    --overlay) overlay="$2"; shift 2 ;;
    --chdir) chdir="$2"; shift 2 ;;
    --go) use_go=1; shift ;;
    --bin) bins+=("$2"); shift 2 ;;
    --timeout) timeout_s="$2"; shift 2 ;;
    --mem) mem="$2"; shift 2 ;;
    --disk) disk="$2"; shift 2 ;;
    --max-output) max_out="$2"; shift 2 ;;
    --) shift; break ;;
    *) usage ;;
  esac
done
[[ -n "$target" && -n "$scratch" && -n "$name" && $# -gt 0 ]] || usage

die() { echo "sandbox-run: $*" >&2; exit 1; }

[[ "$(uname -s)" == Linux ]] || die "requires Linux; do not execute target code on this platform"
command -v bwrap >/dev/null || die "bubblewrap (bwrap) is not installed; do not execute target code"
command -v prlimit >/dev/null || die "prlimit is not installed; do not execute target code"
for n in "$timeout_s" "$mem" "$disk" "$max_out"; do
  [[ "$n" =~ ^[1-9][0-9]*$ ]] || die "limits must be positive integers"
done
[[ "$name" =~ ^[a-z0-9][a-z0-9_-]{0,63}$ ]] || die "--name must match ^[a-z0-9][a-z0-9_-]{0,63}\$"

target="$(realpath -e "$target")"
scratch="$(realpath -e "$scratch")"
[[ -d "$target" && -d "$scratch" ]] || die "--target and --scratch must be directories"
case "$scratch/" in "$target/"*) die "--scratch must be outside the target" ;; esac
case "$scratch" in "$HOME"|/|/tmp) die "--scratch must be a dedicated agent directory" ;; esac

log="$scratch/$name.log" status_file="$scratch/$name.exit"
[[ ! -e "$log" && ! -e "$status_file" ]] || die "$name already ran in this scratch directory; pick a new --name"

safe_rel() {
  local rel="$1"
  [[ -n "$rel" && "$rel" != /* ]] || die "path must be relative: $rel"
  case "/$rel/" in */../*|*/./*) die "path must not contain . or .. components: $rel" ;; esac
}

if [[ $copy_go_work -eq 1 ]]; then
  [[ -f "$target/go.work" ]] || die "--copy-go-work: target has no go.work"
  copies+=(go.work)
  [[ -f "$target/go.work.sum" ]] && copies+=(go.work.sum)
  # Read `use` directives as data; nothing from the target runs on the host.
  while IFS= read -r dir; do
    dir="${dir#./}"
    [[ -n "$dir" ]] && copies+=("$dir")
  done < <(awk '/^use[ \t]*\(/{b=1;next} b&&/^\)/{b=0} b{print $1} /^use[ \t]+[^(]/{print $2}' "$target/go.work")
fi
[[ ${#copies[@]} -gt 0 ]] || die "nothing to copy into /work; pass --copy or --copy-go-work"
for rel in "${copies[@]}"; do
  [[ "$rel" == . ]] || safe_rel "$rel"
  [[ -e "$target/$rel" ]] || die "missing target path: $rel"
done
[[ "$chdir" == . ]] || safe_rel "$chdir"

binds=(--ro-bind "$target" /target)
if [[ -n "$overlay" ]]; then
  overlay="$(realpath -e "$overlay")"
  case "$overlay/" in "$scratch/"*) ;; *) die "--overlay must be inside --scratch" ;; esac
  binds+=(--ro-bind "$overlay" /overlay)
fi

path=/usr/bin
if [[ ${#bins[@]} -gt 0 ]]; then
  for b in "${bins[@]}"; do
    b="$(realpath -e "$b")"
    [[ -f "$b" && -x "$b" ]] || die "--bin must be an executable file: $b"
    case "$b/" in "$target/"*|"$scratch/"*) die "--bin must be a host tool, not a target or scratch file: $b" ;; esac
    binds+=(--ro-bind "$b" "/opt/bin/$(basename "$b")")
  done
  path=/opt/bin:$path
fi
envs=()
if [[ $use_go -eq 1 ]]; then
  # Pick the toolchain the target asks for from the local module cache only.
  # GOTOOLCHAIN=local inside the sandbox stops Go from fetching another one.
  want=
  for f in "$target/go.work" "$target/$chdir/go.mod"; do
    [[ -f "$f" ]] || continue
    want="$(awk '$1=="toolchain"{sub(/^go/,"",$2);print $2;exit}' "$f")"
    [[ -n "$want" ]] || want="$(awk '$1=="go"{print $2;exit}' "$f")"
    [[ -n "$want" ]] && break
  done
  [[ -n "$want" ]] || die "--go: no go.work or go.mod selects a Go version"
  modcache="$(go env GOMODCACHE 2>/dev/null || echo "$HOME/go/pkg/mod")"
  goroot="$modcache/golang.org/toolchain@v0.0.1-go$want.$(go env GOHOSTOS 2>/dev/null || echo linux)-$(go env GOHOSTARCH 2>/dev/null || echo amd64)"
  if [[ ! -x "$goroot/bin/go" ]]; then
    hostroot="$(GOTOOLCHAIN=local go env GOROOT 2>/dev/null || true)"
    if [[ -n "$hostroot" && "$(GOTOOLCHAIN=local go env GOVERSION 2>/dev/null)" == "go$want" ]]; then
      goroot="$hostroot"
    else
      # A newer cached toolchain builds an older module (GOTOOLCHAIN=local);
      # take the oldest cached one at or above the requested version.
      newer="$(ls -d "$modcache"/golang.org/toolchain@v0.0.1-go*."$(go env GOHOSTOS 2>/dev/null || echo linux)-$(go env GOHOSTARCH 2>/dev/null || echo amd64)" 2>/dev/null \
        | sed -E 's/.*toolchain@v0\.0\.1-go([0-9.]+)\..*/\1/' | { cat; echo "$want"; } | sort -V | awk -v w="$want" 'f{print; exit} $0==w{f=1}')"
      if [[ -n "$newer" && -x "${goroot/go$want./go$newer.}/bin/go" ]]; then
        goroot="${goroot/go$want./go$newer.}"
      else
        die "No cached Go toolchain at or above go$want. Outside the sandbox, run: go mod download golang.org/toolchain@v0.0.1-go$want.linux-amd64"
      fi
    fi
  fi
  binds+=(--ro-bind "$goroot" /opt/go --ro-bind "$modcache" /opt/gomodcache)
  path=/opt/go/bin:$path
  envs+=(--setenv GOROOT /opt/go --setenv GOMODCACHE /opt/gomodcache
         --setenv GOCACHE /work/.cache/go-build --setenv GOPATH /work/.cache/gopath
         --setenv GOTMPDIR /work/.cache/gotmp
         --setenv GOPROXY off --setenv GOSUMDB off --setenv GOTOOLCHAIN local
         --setenv GOFLAGS -mod=readonly --setenv GOTELEMETRY off --setenv CGO_ENABLED 0)
fi

# Runs inside the sandbox: copy the read-only target into /work, lay the
# agent's harness files over it, then exec the command.
inner='set -eu
mkdir -p /work/.home /work/.cache/gotmp
while [ "$1" != "--" ]; do
  mkdir -p "/work/$(dirname "$1")"
  if [ "$1" = . ]; then cp -a /target/. /work/; else cp -a "/target/$1" "/work/$1"; fi
  shift
done
shift
if [ -d /overlay ]; then cp -a /overlay/. /work/; fi
cd "/work/$CF_AUDIT_CHDIR"
exec "$@"'

cpu=$(( timeout_s * 4 ))
set +e
bwrap --unshare-all --die-with-parent --new-session --clearenv --cap-drop ALL \
  --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --symlink usr/bin /bin --symlink usr/sbin /sbin \
  --proc /proc --dev /dev --ro-bind-data 3 /etc/hosts \
  --size "$disk" --tmpfs /work --size 268435456 --tmpfs /tmp \
  "${binds[@]}" --remount-ro /dev --remount-ro /proc --remount-ro / \
  --setenv HOME /work/.home --setenv TMPDIR /tmp --setenv PATH "$path" \
  --setenv LANG C.UTF-8 --setenv CF_AUDIT_CHDIR "$chdir" "${envs[@]}" \
  --chdir / \
  -- prlimit --as="$mem" --nproc=1024 --fsize="$disk" --nofile=4096 --cpu="$cpu" -- \
  timeout --kill-after=10 "$timeout_s" /bin/sh -c "$inner" sh "${copies[@]}" -- "$@" \
  3<<<$'127.0.0.1 localhost\n::1 localhost' 2>&1 | head -c "$max_out" > "$log"
rc=${PIPESTATUS[0]}
set -e
echo "$rc" > "$status_file"
size=$(wc -c < "$log")
note=
[[ $size -lt $max_out ]] || note=", TRUNCATED: output reached the cap"
echo "sandbox-run: exit $rc, output in $log ($size bytes, cap $max_out$note)"
exit 0
