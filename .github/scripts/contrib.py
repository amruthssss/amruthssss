"""Writes a contribution summary (since FROM_DATE) into README.md.

GitHub's API only returns one year per query, so the range is split into
chunks and summed. Output goes between the contrib markers in README.md.
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone

USER = os.environ.get("GH_USER", "amruthssss")
FROM = date.fromisoformat(os.environ.get("FROM_DATE", "2025-11-01"))
TOKEN = os.environ["GH_TOKEN"]
README = os.environ.get("README_PATH", "README.md")

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def gql(variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(payload["errors"])
    return payload["data"]["user"]["contributionsCollection"]


def collect(start, end):
    totals = {"commits": 0, "prs": 0, "reviews": 0, "issues": 0}
    days = {}
    cur = start
    while cur <= end:
        chunk_end = min(cur + timedelta(days=364), end)
        c = gql({
            "login": USER,
            "from": datetime.combine(cur, datetime.min.time(), timezone.utc).isoformat(),
            "to": datetime.combine(chunk_end, datetime.max.time(), timezone.utc).isoformat(),
        })
        totals["commits"] += c["totalCommitContributions"] + c["restrictedContributionsCount"]
        totals["prs"] += c["totalPullRequestContributions"]
        totals["reviews"] += c["totalPullRequestReviewContributions"]
        totals["issues"] += c["totalIssueContributions"]
        for w in c["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                dt = date.fromisoformat(d["date"])
                if start <= dt <= end:
                    days[dt] = d["contributionCount"]
        cur = chunk_end + timedelta(days=1)
    return totals, days


def longest_streak(days):
    best = run = 0
    for dt in sorted(days):
        run = run + 1 if days[dt] > 0 else 0
        best = max(best, run)
    return best


def render(totals, days, start, end):
    total = sum(days.values())
    active = sum(1 for v in days.values() if v > 0)
    months = {}
    for dt, v in days.items():
        months[dt.strftime("%Y-%m")] = months.get(dt.strftime("%Y-%m"), 0) + v
    peak = max(months.values()) if months else 1
    rows = []
    for key in sorted(months):
        n = months[key]
        bar = "█" * max(1 if n else 0, round(n / peak * 24))
        label = datetime.strptime(key, "%Y-%m").strftime("%b %Y")
        rows.append(f"{label:<9} {bar} {n}")
    span = f"{start.strftime('%b %Y')} – {end.strftime('%b %Y')}"
    return (
        f"**{total:,} contributions** · {span}\n\n"
        "| Commits | Pull requests | Code reviews | Issues | Active days | Longest streak |\n"
        "|:---:|:---:|:---:|:---:|:---:|:---:|\n"
        f"| {totals['commits']:,} | {totals['prs']:,} | {totals['reviews']:,} | "
        f"{totals['issues']:,} | {active} | {longest_streak(days)} days |\n\n"
        "```text\n" + "\n".join(rows) + "\n```\n"
    )


def main():
    end = date.today()
    totals, days = collect(FROM, end)
    block = render(totals, days, FROM, end)
    text = open(README, encoding="utf-8").read()
    pattern = re.compile(r"(<!--START_SECTION:contrib-->).*?(<!--END_SECTION:contrib-->)", re.S)
    if not pattern.search(text):
        raise SystemExit("contrib markers not found in README")
    new = pattern.sub(lambda m: f"{m.group(1)}\n{block}{m.group(2)}", text)
    if new != text:
        open(README, "w", encoding="utf-8").write(new)


if __name__ == "__main__":
    main()
