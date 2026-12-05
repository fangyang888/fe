#!/usr/bin/env bash
set -euo pipefail

release_files=(
  dist server/dist server/package.json server/pnpm-lock.yaml server/sql admin/dist
  python-agent/src python-agent/README.md python-agent/pyproject.toml
  python-agent/uv.lock python-agent/.python-version python-agent/.deploy-bin/uv
  wv-agent/bin wv-agent/src wv-agent/package.json wv-agent/README.md wv-agent/SKILL.md
  ecosystem.config.cjs deploy/nginx.conf
)
ssh_target="$ECS_USER@$ECS_HOST"
ssh_command=(sshpass -e ssh -o StrictHostKeyChecking=accept-new -o ConnectTimeout=30
  -o ServerAliveInterval=15 -o ServerAliveCountMax=4)
transport=$("${ssh_command[@]}" -- "$ssh_target" '
  mkdir -p /home/deploy/fe || exit 1
  if command -v rsync >/dev/null 2>&1; then printf rsync; else printf tar; fi
')
case "$transport" in
  rsync)
    # CI 每次重新构建，按内容比较才能跳过时间戳变化的文件。
    exec rsync -rltz --relative --executability --omit-dir-times --checksum --delay-updates \
      --stats --timeout=120 --exclude='*.tsbuildinfo' -e "${ssh_command[*]}" \
      "${release_files[@]}" "$ssh_target:/home/deploy/fe/"
    ;;
  tar) echo 'Comparing release checksums over SSH.' ;;
  *) echo 'Unable to determine the ECS upload method.' >&2; exit 1 ;;
esac

work_dir=$(mktemp -d)
trap 'rm -rf -- "$work_dir"' EXIT
manifest="$work_dir/checksums"
archive="$work_dir/release.tar.gz"
find "${release_files[@]}" -type f ! -name '*.tsbuildinfo' -print0 |
  LC_ALL=C sort -z | xargs -0 sha256sum --zero -- > "$manifest"

# 服务器只返回每个文件是否匹配，上传路径始终由 runner 自己生成。
matches=$("${ssh_command[@]}" -- "$ssh_target" 'bash -c '\''
  set -eu
  cd /home/deploy/fe
  command -v sha256sum >/dev/null
  while IFS= read -r -d "" record; do
    path=${record:66}
    if [[ -f "$path" && ! -L "$path" ]]; then
      existing=$(sha256sum < "$path")
      if [[ "${existing%% *}" == "${record:0:64}" ]]; then
        printf 1
        continue
      fi
    fi
    printf 0
  done
'\''' < "$manifest")

if [[ ! "$matches" =~ ^[01]+$ ]]; then
  echo 'ECS returned an invalid checksum comparison.' >&2
  exit 1
fi

changed_files=()
index=0
while IFS= read -r -d '' record; do
  if [[ "${matches:index:1}" == 0 ]]; then
    changed_files+=("${record:66}")
  fi
  index=$((index + 1))
done < "$manifest"
if (( index != ${#matches} )); then
  echo 'ECS did not return a checksum result for each release file.' >&2
  exit 1
fi
find "${release_files[@]}" -type l ! -name '*.tsbuildinfo' -print0 | LC_ALL=C sort -z > "$work_dir/links"
while IFS= read -r -d '' path; do
  changed_files+=("$path")
done < "$work_dir/links"

if (( ${#changed_files[@]} == 0 )); then
  echo 'ECS already has all release files. No upload needed.'
  exit 0
fi

# 固定归档元数据，让相同内容在重跑后仍能复用未传完的压缩包。
printf '%s\0' "${changed_files[@]}" |
  tar -czf "$archive" --format=gnu --owner=0 --group=0 --mtime=@0 --no-recursion --null -T -
digest=$(sha256sum < "$archive")
digest=${digest%% *}
size=$(wc -c < "$archive")
size=$((size))

offset=$("${ssh_command[@]}" -- "$ssh_target" '
  set -eu
  read -r digest size
  cd /home/deploy/fe
  umask 077
  mkdir -p .deploy-upload
  cd .deploy-upload
  if [ "$(cat sha256 2>/dev/null || true)" != "$digest" ] || [ ! -f release.tar.gz ]; then
    : > release.tar.gz
    printf "%s\n" "$digest" > sha256
  fi
  offset=$(wc -c < release.tar.gz)
  if [ "$offset" -gt "$size" ]; then
    : > release.tar.gz
    offset=0
  fi
  printf "%s" "$((offset))"
' <<< "$digest $size")

if [[ ! "$offset" =~ ^[0-9]+$ ]] || (( offset > size )); then
  echo 'ECS returned an invalid upload offset.' >&2
  exit 1
fi
printf 'Uploading %s changed files (%s compressed bytes, %s already received).\n' \
  "${#changed_files[@]}" "$size" "$offset"

{
  printf '%s %s\n' "$digest" "$size"
  tail -c "+$((offset + 1))" "$archive"
} | "${ssh_command[@]}" -- "$ssh_target" '
  set -eu
  read -r digest size
  cd /home/deploy/fe/.deploy-upload
  [ "$(cat sha256)" = "$digest" ]
  cat >> release.tar.gz
  if [ "$(wc -c < release.tar.gz)" -ne "$size" ]; then
    echo "Release upload incomplete. The received bytes are available for retry." >&2
    exit 1
  fi
  if ! printf "%s  release.tar.gz\n" "$digest" | sha256sum --check --status; then
    : > release.tar.gz
    echo "Release checksum verification failed. Retry will start a fresh upload." >&2
    exit 1
  fi
  tar -xzmf release.tar.gz --no-same-owner -C ..
  rm -f -- release.tar.gz sha256
  echo "Release upload verified and extracted."
'
