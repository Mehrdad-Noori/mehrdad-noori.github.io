#!/usr/bin/env python3
"""Reads the GitHub numbers and saves them to _data/github_cards.json.

The site draws its own GitHub cards from that file, so nothing is loaded from other servers when
somebody opens a page. The deploy workflow runs this before every build. If GitHub cannot be
reached, the file that is already in the repository is kept.

The workflow cannot see private repositories. Their totals (only numbers, no names) are kept in
_data/github_private.json and added to the public numbers. To count them again, run this on your own
computer, signed in with `gh auth login`, and push that file:

    python3 bin/github_cards.py --private

The rank follows github-readme-stats (MIT) and the trophies follow github-profile-trophy (MIT).
"""

import datetime
import json
import os
import re
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "_data", "repositories.yml")
OUTPUT = os.path.join(ROOT, "_data", "github_cards.json")
PRIVATE = os.path.join(ROOT, "_data", "github_private.json")
LEVELS = ["C", "B", "A", "AA", "AAA", "S", "SS", "SSS"]
TROPHIES = {
    "Stars": [(1, "First Star"), (10, "Middle Star"), (30, "You are a Star"), (50, "High Star"), (100, "Super Star"),
              (200, "Stargazer"), (700, "High Stargazer"), (2000, "Super Stargazer")],
    "Commits": [(1, "First Commit"), (10, "Middle Committer"), (100, "High Committer"), (200, "Hyper Committer"),
                (500, "Ultra Committer"), (1000, "Super Committer"), (2000, "Deep Committer"), (4000, "God Committer")],
    "Followers": [(1, "First Friend"), (10, "Many Friends"), (20, "Dynamic User"), (50, "Active User"),
                  (100, "Famous User"), (200, "Hyper Celebrity"), (400, "Ultra Celebrity"), (1000, "Super Celebrity")],
    "Experience": [(2, "Newbie"), (6, "Junior Dev"), (11, "Intermediate Dev"), (18, "Experienced Dev"),
                   (28, "Expert Dev"), (40, "Master Dev"), (55, "Grandmaster"), (70, "Seasoned Veteran")],
    "Repositories": [(1, "First Repository"), (10, "Middle Repo Creator"), (20, "High Repo Creator"),
                     (30, "Hyper Repo Creator"), (35, "Ultra Repo Creator"), (40, "Super Repo Creator"),
                     (45, "Deep Repo Creator"), (50, "God Repo Creator")],
    "PullRequest": [(1, "First Pull"), (10, "Middle Puller"), (20, "High Puller"), (50, "Hyper Puller"),
                    (100, "Ultra Puller"), (200, "Super Puller"), (500, "Deep Puller"), (1000, "God Puller")],
}


def read_lists():
    """Returns the user name and all repositories named in _data/repositories.yml."""
    lists, key = {}, None
    for line in open(SOURCE, encoding="utf-8"):
        if m := re.match(r"(\w+):\s*$", line):
            key = m.group(1)
        elif (m := re.match(r"\s+-\s+(\S+)", line)) and key:
            lists.setdefault(key, []).append(m.group(1))
    repos = lists.get("selected_repos", []) + lists.get("github_repos", [])
    return lists["github_users"][0], list(dict.fromkeys(repos))


def ask(query):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query}).encode(),
        {"Authorization": "bearer " + os.environ["GITHUB_TOKEN"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as answer:
        reply = json.load(answer)
    if reply.get("errors"):
        raise RuntimeError(reply["errors"][0].get("message"))
    return reply["data"]


def all_years(fields):
    """Asks for the contributions of every year since GitHub started."""
    return "\n".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z") {{ {fields} }}'
        for y in range(2008, datetime.date.today().year + 1))


def total(user, field):
    return sum(user[key][field] for key in user if re.fullmatch(r"y\d{4}", key))


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def count_private(login):
    """Counts the work in private repositories, which only the owner's own login can see."""
    def gh(*args, body=None):
        return json.loads(subprocess.run(["gh", "api", *args], input=body, capture_output=True, text=True, check=True).stdout)

    query = f"""query {{
      prs: search(query: "author:{login} is:pr is:private", type: ISSUE) {{ issueCount }}
      issues: search(query: "author:{login} is:issue is:private", type: ISSUE) {{ issueCount }}
      user(login: "{login}") {{
        repositories(ownerAffiliations: OWNER, privacy: PRIVATE) {{ totalCount }}
        repositoriesContributedTo(privacy: PRIVATE, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {{ totalCount }}
        {all_years("restrictedContributionsCount")} }} }}"""
    found = gh("graphql", "--input", "-", body=json.dumps({"query": query}))["data"]
    commits = gh(f"search/commits?q=author:{login}+is:private&per_page=1")
    if commits["incomplete_results"]:
        raise RuntimeError("GitHub did not finish counting the commits, try again")
    private = {
        "counted": datetime.date.today().isoformat(),
        "commits": commits["total_count"],
        "prs": found["prs"]["issueCount"],
        "issues": found["issues"]["issueCount"],
        "repositories": found["user"]["repositories"]["totalCount"],
        "contributed_to": found["user"]["repositoriesContributedTo"]["totalCount"],
        "contributions": total(found["user"], "restrictedContributionsCount"),
    }
    save(PRIVATE, private)
    print("private work:", private)


def short(number):
    return f"{number / 1000:.1f}k" if number > 999 else str(number)


def rank(commits, prs, issues, reviews, stars, followers):
    grow, settle = (lambda x: 1 - 2**-x), (lambda x: x / (1 + x))
    score = (2 * grow(commits / 1000) + 3 * grow(prs / 50) + grow(issues / 25) + grow(reviews / 2)
             + 4 * settle(stars / 50) + settle(followers / 10)) / 12
    top = 100 * (1 - score)
    limits = [1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100]
    names = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"]
    return next(n for limit, n in zip(limits, names) if top <= limit), round(100 - top, 1)


def trophy(title, score):
    steps = TROPHIES[title]
    level = max((i for i, (need, _) in enumerate(steps) if score >= need), default=-1)
    if level < 1:  # the lowest level is not shown
        return None
    need, message = steps[level]
    done = 1 if level == len(steps) - 1 else (score - need) / (steps[level + 1][0] - need)
    return {"title": title, "rank": LEVELS[level], "message": message, "score": short(score) + "pt",
            "bar": round(80 * done, 1), "order": level}


def main():
    login, repos = read_lists()
    if "--private" in sys.argv:
        return count_private(login)
    today = datetime.datetime.now(datetime.timezone.utc)
    user = ask(f"""query {{ user(login: "{login}") {{
      name createdAt followers {{ totalCount }} pullRequests {{ totalCount }} issues {{ totalCount }}
      repositoriesContributedTo(privacy: PUBLIC, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {{ totalCount }}
      lastYear: contributionsCollection {{ totalCommitContributions restrictedContributionsCount totalPullRequestReviewContributions }}
      repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, orderBy: {{direction: DESC, field: STARGAZERS}}) {{
        totalCount nodes {{ stargazerCount createdAt }} }}
      {all_years("totalCommitContributions restrictedContributionsCount")} }} }}""")["user"]
    found = ask("query { " + "\n".join(
        f'r{i}: repository(owner: "{r.split("/")[0]}", name: "{r.split("/")[1]}") {{ description stargazerCount forkCount primaryLanguage {{ name color }} }}'
        for i, r in enumerate(repos)) + " }")

    own = user["repositories"]["nodes"]
    stars = sum(r["stargazerCount"] for r in own)
    private = json.load(open(PRIVATE, encoding="utf-8"))
    newer = max(0, total(user, "restrictedContributionsCount") - private["contributions"])  # private work since that count
    commits = total(user, "totalCommitContributions") + private["commits"] + newer
    prs, issues = user["pullRequests"]["totalCount"] + private["prs"], user["issues"]["totalCount"] + private["issues"]
    contributed = user["repositoriesContributedTo"]["totalCount"] + private["contributed_to"]
    last = user["lastYear"]
    followers = user["followers"]["totalCount"]
    start = min([user["createdAt"]] + [r["createdAt"] for r in own])
    days = (today - datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))).days
    level, top = rank(commits, prs, issues, last["totalPullRequestReviewContributions"], stars, followers)
    trophies = [trophy("Stars", stars), trophy("Commits", last["totalCommitContributions"] + last["restrictedContributionsCount"]),
                trophy("Followers", followers), trophy("Experience", days // 100),
                trophy("Repositories", user["repositories"]["totalCount"] + private["repositories"]), trophy("PullRequest", prs)]
    data = {
        "user": login,
        "rank": level,
        "rank_percent": top,
        "stats": [
            {"icon": "star", "label": "Total Stars Earned", "value": short(stars)},
            {"icon": "commit", "label": "Total Commits", "value": short(commits)},
            {"icon": "pull", "label": "Total PRs", "value": short(prs)},
            {"icon": "issue", "label": "Total Issues", "value": short(issues)},
            {"icon": "repo", "label": "Contributed to (last year)", "value": short(contributed)},
        ],
        "trophies": sorted((t for t in trophies if t), key=lambda t: -t.pop("order")),
        "repos": {
            r: {
                "description": " ".join((found[f"r{i}"]["description"] or "").split()),
                "language": (found[f"r{i}"]["primaryLanguage"] or {}).get("name"),
                "color": (found[f"r{i}"]["primaryLanguage"] or {}).get("color"),
                "stars": short(found[f"r{i}"]["stargazerCount"]),
                "forks": short(found[f"r{i}"]["forkCount"]),
            }
            for i, r in enumerate(repos)
        },
    }
    save(OUTPUT, data)
    print(f"{len(repos)} repositories and {len(data['trophies'])} trophies saved to {os.path.relpath(OUTPUT, ROOT)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # keep the numbers that are already in the repository
        sys.exit(f"GitHub numbers not updated: {error}")
