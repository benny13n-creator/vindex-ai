#!/usr/bin/env bash
# CI tools only. No initdb, connection, cluster adoption, or service start here.
# Trust: https://www.postgresql.org/download/linux/ubuntu/ (PGDG signing key).
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$(id -u)" -ne 0
test -n "${RUNNER_TEMP:-}"
test "${VINDEX_PG_BIN:-}" = /usr/lib/postgresql/17/bin
# This installer is intentionally restricted to the selected standard runner.
test "$(. /etc/os-release; printf '%s:%s' "$ID" "$VERSION_ID")" = ubuntu:24.04
test "$(dpkg --print-architecture)" = amd64
command -v psql >/dev/null && psql --version # Observe image major; never connect.
work=$(mktemp -d "$RUNNER_TEMP/s1213-pgdg.XXXXXXXX")
tag=${work##*/}
key="/usr/share/keyrings/$tag.asc"
repo="/etc/apt/sources.list.d/$tag.list"
conf=/etc/postgresql-common/createcluster.conf
policy=/usr/sbin/policy-rc.d
fingerprint=B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8
test -f "$conf" && test ! -L "$conf"
test ! -e "$key" && test ! -e "$repo"
# Owned backups only; restore even after apt failure. Never remove a DB directory.
conf_saved=0; policy_saved=0; policy_changed=0
cleanup() {
  status=$?
  trap - EXIT
  if [ "$conf_saved" = 1 ]; then sudo cp -a "$work/createcluster.conf" "$conf" || status=1; fi
  if [ "$policy_changed" = 1 ]; then
    sudo rm -f -- "$policy" || status=1
    if [ "$policy_saved" = 1 ]; then sudo cp -a "$work/policy-rc.d" "$policy" || status=1; fi
  fi
  sudo rm -f -- "$repo" "$key" || status=1
  exit "$status"
}
trap cleanup EXIT
curl --proto '=https' --tlsv1.2 --fail --silent --show-error --max-time 60 \
  https://www.postgresql.org/media/keys/ACCC4CF8.asc -o "$work/pgdg.asc"
observed=$(gpg --batch --show-keys --with-colons "$work/pgdg.asc" | awk -F: '$1=="pub" {primary=1;next} primary && $1=="fpr" {print $10;primary=0}')
test "$observed" = "$fingerprint"
sudo install -m 0644 "$work/pgdg.asc" "$key"
printf 'deb [signed-by=%s] https://apt.postgresql.org/pub/repos/apt noble-pgdg main\n' "$key" | sudo tee "$repo" >/dev/null
sudo cp -a "$conf" "$work/createcluster.conf"
conf_saved=1
if [ -e "$policy" ] || [ -L "$policy" ]; then
  sudo cp -a "$policy" "$work/policy-rc.d"
  policy_saved=1
fi
pg_lsclusters --no-header > "$work/clusters.before"
# Prevent package post-install from creating a default/root-owned test cluster.
sed '/^[[:space:]]*create_main_cluster[[:space:]]*=/d' "$work/createcluster.conf" > "$work/no-cluster.conf"
printf '\ncreate_main_cluster = false\n' >> "$work/no-cluster.conf"
sudo install -m 0644 "$work/no-cluster.conf" "$conf"
policy_changed=1
sudo rm -f -- "$policy" # Do not follow an existing policy symlink when writing.
printf '#!/bin/sh\nexit 101\n' | sudo tee "$policy" >/dev/null
sudo chmod 0755 "$policy"
sudo apt-get update
server=$(apt-cache policy postgresql-17 | awk '/Candidate:/ {print $2}')
client=$(apt-cache policy postgresql-client-17 | awk '/Candidate:/ {print $2}')
# Exact candidates must be PGDG packages for this Ubuntu major, not an arbitrary repo.
[[ "$server" =~ ^17\.[0-9]+.*\.pgdg24\.04 ]] && [[ "$client" =~ ^17\.[0-9]+.*\.pgdg24\.04 ]]
apt-cache madison postgresql-17 | grep -F "$server" | grep -F 'https://apt.postgresql.org/pub/repos/apt noble-pgdg/main' >/dev/null
apt-cache madison postgresql-client-17 | grep -F "$client" | grep -F 'https://apt.postgresql.org/pub/repos/apt noble-pgdg/main' >/dev/null
sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  "postgresql-17=$server" "postgresql-client-17=$client"
pg_lsclusters --no-header > "$work/clusters.after"
cmp "$work/clusters.before" "$work/clusters.after"
for tool in postgres initdb pg_ctl psql; do
  version=$("$VINDEX_PG_BIN/$tool" --version)
  printf '%s\n' "$version"
  [[ "$version" =~ \(PostgreSQL\)[[:space:]]17\. ]]
done
mkdir -p "$RUNNER_TEMP/beni-s1213"
printf '{"method":"signed-pgdg-apt","fingerprint":"%s","server":"%s","client":"%s","clusters_unchanged":true}\n' \
  "$observed" "$server" "$client" > "$RUNNER_TEMP/beni-s1213/pg17-install.json"
# EXIT restores CI-host package policy; LAB runs later, still as the runner user.
