#!/usr/bin/env bash
# Deploy one commit of main to the EC2 host (D-061): fast-forward its checkout from a git bundle,
# rebuild the image, restart the private services and verify them; when verification fails,
# return the host to the commit it ran before and bring that back up. The public tunnel is not
# touched. Run from a checkout that contains the commit:
#
#   bash deploy/ship.sh <commit>
#
# EKYC_SSH_CONFIG / EKYC_SSH_HOST / EKYC_REMOTE_DIR override ~/.ssh/ekyc-ec2.conf, ekyc-ec2, ekyc.
set -euo pipefail

sha=$(git rev-parse --verify "${1:?usage: deploy/ship.sh <commit>}^{commit}")
dir=${EKYC_REMOTE_DIR:-ekyc}
remote() { ssh -F "${EKYC_SSH_CONFIG:-$HOME/.ssh/ekyc-ec2.conf}" "${EKYC_SSH_HOST:-ekyc-ec2}" "$@"; }

old=$(remote "git -C $dir rev-parse HEAD")
if [ -n "$(remote "git -C $dir status --porcelain --untracked-files=normal")" ]; then
  echo "the EC2 checkout has local changes; deploy by hand after cleaning it" >&2
  exit 1
fi
if git merge-base --is-ancestor "$sha" "$old"; then
  echo "EC2 already runs ${old:0:12}, which contains ${sha:0:12}"
  exit 0
fi
if ! git merge-base --is-ancestor "$old" "$sha"; then
  echo "${sha:0:12} is not a fast-forward of the deployed ${old:0:12}" >&2
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git update-ref refs/heads/ekyc-release "$sha"
git bundle create -q "$work/release.bundle" ekyc-release "^$old"
git update-ref -d refs/heads/ekyc-release
remote "cat > /tmp/ekyc-release.bundle" < "$work/release.bundle"
remote "cd $dir && git bundle verify -q /tmp/ekyc-release.bundle \
  && git fetch -q /tmp/ekyc-release.bundle ekyc-release && git merge -q --ff-only $sha \
  && rm /tmp/ekyc-release.bundle"
echo "EC2 checkout: ${old:0:12} -> ${sha:0:12}"
if ! grep -qv '\.md$' <<< "$(git diff --name-only "$old" "$sha")"; then
  echo "only Markdown changed: the running services are kept"  # the app ships no .md content
  exit 0
fi

up() { remote "cd $dir && make deploy-build && make deploy-up && make deploy-check"; }
if up; then
  remote "docker image prune -f" > /dev/null
  echo "deployed ${sha:0:12}"
  exit 0
fi
echo "verification failed; returning EC2 to ${old:0:12}" >&2
remote "git -C $dir reset -q --hard $old"  # ignored files (deploy/.env, data/) are kept
up
exit 1
