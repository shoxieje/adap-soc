"""Whether a push to main is a merge whose exact tree already passed `check` on its pull request.

Prints the pull request's number when it is, nothing otherwise; the push then runs every check
it would have run. Same tree means the same files: a squash merge of a pull request that was up
to date with main. Env: GITHUB_REPOSITORY, GITHUB_TOKEN, SHA (the pushed commit).
"""

import json
import os
import sys
import urllib.request

API = "https://api.github.com"


def get(path: str) -> object:
    request = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def tree(repo: str, sha: str) -> str:
    return get(f"/repos/{repo}/git/commits/{sha}")["tree"]["sha"]  # type: ignore[index]


def main() -> None:
    repo, sha = os.environ["GITHUB_REPOSITORY"], os.environ["SHA"]
    pulls = get(f"/repos/{repo}/commits/{sha}/pulls")
    merged = [p for p in pulls if isinstance(p, dict) and p.get("merged_at")]  # type: ignore[union-attr]
    if len(merged) != 1:
        print("no single merged pull request for this commit", file=sys.stderr)
        return
    pull = merged[0]
    head = pull["head"]["sha"]
    if tree(repo, head) != tree(repo, sha):
        print(f"#{pull['number']}: main differs from what its check tested", file=sys.stderr)
        return
    runs = get(f"/repos/{repo}/actions/runs?head_sha={head}&event=pull_request")
    passed = [
        r
        for r in runs["workflow_runs"]  # type: ignore[index]
        if r["name"] == "check" and r["conclusion"] == "success"
    ]
    if not passed:
        print(f"#{pull['number']}: no passed check on {head[:12]}", file=sys.stderr)
        return
    print(pull["number"])


if __name__ == "__main__":
    main()
