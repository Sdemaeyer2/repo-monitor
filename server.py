#!/usr/bin/env python3
"""Repo monitor: a local dashboard of the GitHub repositories you manage.

Run:   python3 server.py            (then open http://localhost:8765)
Needs: the GitHub CLI, logged in once with `gh auth login`.

GitHub data is fetched through `gh api graphql`, so no token is stored here.
Optionally scans a local folder for clones and shows uncommitted / unpushed work.
Websites: Netlify sites (via the `netlify` CLI's login, if present), Quarto's
_publish.yml, GitHub deployments and the repo homepage; each URL is checked live.
Python standard library only.
"""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("REPO_MONITOR_PORT", "8765"))
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
DEFAULT_CONFIG = {
    # Folders scanned for local clones (depth-limited).
    "scan_roots": [os.path.expanduser("~/Documents")],
    "scan_depth": 5,
    # Repos to leave out, as "owner/name".
    "hide": [],
}
STATUS_TIMEOUT = 25      # seconds per `git status`
LOCAL_MAX_AGE = 15 * 60  # rescan local clones after this many seconds
SKIP_DIRS = {"node_modules", ".Rproj.user", "renv", "_site", "_freeze", ".venv",
             "venv", "__pycache__", "Library", ".quarto", "site-packages"}

QUERY = """
query($cursor: String) {
  viewer {
    login
    repositories(first: 50, after: $cursor,
                 ownerAffiliations: [OWNER, ORGANIZATION_MEMBER, COLLABORATOR],
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        nameWithOwner url description isPrivate isArchived isFork
        pushedAt updatedAt stargazerCount
        viewerPermission
        primaryLanguage { name color }
        homepageUrl
        publishYml: object(expression: "HEAD:_publish.yml") { ... on Blob { text } }
        deployments(last: 10) {
          nodes { environment createdAt latestStatus { state environmentUrl } }
        }
        issues(states: OPEN) { totalCount }
        pullRequests(states: OPEN) { totalCount }
        defaultBranchRef {
          name
          target {
            ... on Commit {
              committedDate messageHeadline
              author { name }
              statusCheckRollup { state }
            }
          }
        }
      }
    }
  }
}
"""


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            cfg.update(json.load(f))
    else:
        with open(CONFIG_PATH, "w") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
    return cfg


def run(cmd, cwd=None, timeout=60):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------- GitHub

def fetch_github():
    repos, cursor, login = [], None, None
    while True:
        cmd = ["gh", "api", "graphql", "-f", "query=" + QUERY]
        if cursor:
            cmd += ["-f", "cursor=" + cursor]
        code, out, err = run(cmd)
        if code != 0:
            raise RuntimeError(err.strip() or "gh api failed")
        data = json.loads(out)["data"]["viewer"]
        login = data["login"]
        page = data["repositories"]
        for n in page["nodes"]:
            head = (n.get("defaultBranchRef") or {}).get("target") or {}
            ci = (head.get("statusCheckRollup") or {}).get("state")
            repos.append({
                "name": n["nameWithOwner"],
                "url": n["url"],
                "description": n["description"] or "",
                "homepage": n["homepageUrl"] or "",
                "private": n["isPrivate"],
                "archived": n["isArchived"],
                "fork": n["isFork"],
                "permission": n["viewerPermission"],
                "pushed_at": n["pushedAt"],
                "updated_at": n["updatedAt"],
                "stars": n["stargazerCount"],
                "language": (n.get("primaryLanguage") or {}).get("name"),
                "language_color": (n.get("primaryLanguage") or {}).get("color"),
                "issues": n["issues"]["totalCount"],
                "prs": n["pullRequests"]["totalCount"],
                "branch": (n.get("defaultBranchRef") or {}).get("name"),
                "last_commit": head.get("committedDate"),
                "last_message": head.get("messageHeadline"),
                "last_author": (head.get("author") or {}).get("name"),
                "ci": ci,
                "publish_yml": ((n.get("publishYml") or {}).get("text")) or "",
                "deployments": [d for d in (n.get("deployments") or {}).get("nodes", [])
                                if (d.get("latestStatus") or {}).get("environmentUrl")],
            })
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return login, repos


# ---------------------------------------------------------------- websites
# A repo's sites come from four places: Netlify's own site list (sites linked to
# the repo, or named by id in _publish.yml), _publish.yml (`quarto publish`),
# GitHub deployments (GitHub Pages, Vercel, ...) and the repo's homepage field.
# Each URL is then fetched once to see whether it is up and who serves it.

URL_CHECK_MAX_AGE = 10 * 60
URL_CACHE = {}


def fetch_netlify():
    """All Netlify sites, via the netlify CLI's own login. None if unavailable."""
    try:
        code, out, err = run(["netlify", "api", "listSites", "--data",
                              json.dumps({"per_page": 200})], timeout=40)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if code != 0:
        return None
    try:
        sites = json.loads(out)
    except ValueError:
        return None
    result = []
    for x in sites:
        url = x.get("ssl_url") or x.get("url") or ""
        if x.get("custom_domain"):
            url = "https://" + x["custom_domain"]
        result.append({
            "id": x.get("id"), "name": x.get("name"), "url": url,
            "admin_url": x.get("admin_url"),
            "repo": remote_slug((x.get("build_settings") or {}).get("repo_url") or ""),
            "published_at": (x.get("published_deploy") or {}).get("published_at"),
        })
    return result


def parse_publish_yml(text):
    """Quarto's _publish.yml: [{provider, id, url}]."""
    out, provider = [], None
    for line in text.splitlines():
        stripped = line.strip().lstrip("- ").strip()
        if stripped.endswith(":") and not stripped.startswith(("id", "url", "source")):
            provider = stripped[:-1]
            continue
        if provider and ":" in stripped:
            key, val = stripped.split(":", 1)
            key, val = key.strip(), val.strip().strip("'\"")
            if key == "id":
                out.append({"provider": provider, "id": val, "url": None})
            elif key == "url":
                if out and out[-1]["provider"] == provider and not out[-1]["url"]:
                    out[-1]["url"] = val
                else:
                    out.append({"provider": provider, "id": None, "url": val})
    return out


PROVIDER_NAMES = {"netlify": "Netlify", "quarto-pub": "Quarto Pub", "gh-pages": "GitHub Pages",
                  "github-pages": "GitHub Pages", "connect": "Posit Connect",
                  "posit-connect-cloud": "Posit Connect Cloud", "huggingface": "Hugging Face"}


def norm_url(u):
    u = (u or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    return u.rstrip("/")


def guess_provider(url, server=""):
    host = url.split("://", 1)[-1].split("/", 1)[0].lower()
    server = (server or "").lower()
    if host.endswith(".netlify.app") or "netlify" in server:
        return "Netlify"
    if host.endswith(".github.io") or server == "github.com":
        return "GitHub Pages"
    if host.endswith("quarto.pub"):
        return "Quarto Pub"
    if host.endswith(".vercel.app") or "vercel" in server:
        return "Vercel"
    if host.endswith(".pages.dev") or "cloudflare" in server:
        return "Cloudflare"
    if host.endswith("shinyapps.io"):
        return "shinyapps.io"
    return ""


def check_url(url):
    """(http status or None, server header), cached for a while."""
    hit = URL_CACHE.get(url)
    if hit and time.time() - hit[0] < URL_CHECK_MAX_AGE:
        return hit[1]
    import urllib.request, urllib.error
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "repo-monitor"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            res = (r.status, r.headers.get("Server", ""))
    except urllib.error.HTTPError as e:
        res = (e.code, e.headers.get("Server", "") if e.headers else "")
    except Exception:
        res = (None, "")
    URL_CACHE[url] = (time.time(), res)
    return res


def attach_sites(repos, netlify):
    netlify = netlify or []
    by_id = {s["id"]: s for s in netlify}
    used = set()
    for r in repos:
        sites = {}

        def add(url, provider, source, **extra):
            u = norm_url(url)
            if not u or "github.com/" in u:
                return
            site = sites.setdefault(u, {"url": u, "provider": provider, "sources": []})
            site["provider"] = site["provider"] or provider
            if source not in site["sources"]:
                site["sources"].append(source)
            for k, v in extra.items():
                if v:
                    site[k] = v

        for ns in netlify:
            if ns["repo"] and ns["repo"] == r["name"].lower():
                used.add(ns["id"])
                add(ns["url"], "Netlify", "Netlify (gekoppeld aan repo)",
                    deployed_at=ns["published_at"], admin_url=ns["admin_url"], site_name=ns["name"])
        for p in parse_publish_yml(r.pop("publish_yml", "")):
            ns = by_id.get(p["id"]) if p["id"] else None
            if ns:
                used.add(ns["id"])
                add(ns["url"], "Netlify", "_publish.yml",
                    deployed_at=ns["published_at"], admin_url=ns["admin_url"], site_name=ns["name"])
            if p["url"]:
                add(p["url"], PROVIDER_NAMES.get(p["provider"], p["provider"]), "_publish.yml")
        for d in r.pop("deployments", []):
            env = d.get("environment") or ""
            add(d["latestStatus"]["environmentUrl"], PROVIDER_NAMES.get(env, ""),
                "GitHub deployment (" + env + ")", deployed_at=d.get("createdAt"))
        if r.get("homepage"):
            add(r["homepage"], "", "homepage-veld")
        r["sites"] = list(sites.values())

    unlinked = [dict(s, url=norm_url(s["url"])) for s in netlify if s["id"] not in used]

    # Check every URL once, in parallel.
    targets = [s for r in repos for s in r["sites"]] + unlinked
    urls = sorted({s["url"] for s in targets})
    with ThreadPoolExecutor(max_workers=16) as ex:
        checked = dict(zip(urls, ex.map(check_url, urls)))
    for s in targets:
        status, server = checked[s["url"]]
        s["status"], s["server"] = status, server
        s["provider"] = s.get("provider") or guess_provider(s["url"], server) or "andere"
    return unlinked


# ---------------------------------------------------------------- local clones

def find_clones(roots, depth):
    found = []
    for root in roots:
        root = os.path.expanduser(root)
        base = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, _ in os.walk(root):
            if ".git" in dirnames:
                found.append(dirpath)
                dirnames[:] = []  # do not descend into a repo
                continue
            if dirpath.count(os.sep) - base >= depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d not in SKIP_DIRS]
    return found


def remote_slug(url):
    url = url.strip()
    if "github.com" not in url:
        return None
    tail = url.split("github.com", 1)[1].lstrip(":/")
    if tail.endswith(".git"):
        tail = tail[:-4]
    return tail.strip("/").lower() or None


def inspect_clone(path):
    """Cheap checks first; `git status` can hang on cloud-synced folders
    (files not downloaded), so it gets a short timeout and may come back unknown."""
    def safe(cmd, timeout):
        try:
            return run(cmd, cwd=path, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None, "", "timeout"
    _, out, _ = safe(["git", "remote", "get-url", "origin"], 15)
    slug = remote_slug(out) if out else None
    _, out, _ = safe(["git", "rev-parse", "--abbrev-ref", "HEAD"], 15)
    branch = out.strip() or None
    code, out, _ = safe(["git", "rev-list", "--left-right", "--count", "HEAD...@{u}"], 20)
    upstream = code == 0
    ahead, behind = (int(x) for x in out.split()) if upstream else (0, 0)
    code, out, _ = safe(["git", "--no-optional-locks", "status", "--porcelain"], STATUS_TIMEOUT)
    dirty = len([l for l in out.splitlines() if l.strip()]) if code == 0 else None
    return {"path": path, "slug": slug, "branch": branch, "ahead": ahead,
            "behind": behind, "dirty": dirty, "upstream": upstream}


def scan_local(cfg):
    clones = find_clones(cfg["scan_roots"], cfg["scan_depth"])
    with ThreadPoolExecutor(max_workers=16) as ex:
        return list(ex.map(inspect_clone, clones))


# The local scan is slow on cloud-synced folders, so it runs in the background
# and the API serves the last result.
LOCAL = {"clones": None, "at": 0, "busy": False}
LOCAL_LOCK = threading.Lock()


def refresh_local(force=False):
    with LOCAL_LOCK:
        if LOCAL["busy"] or (not force and time.time() - LOCAL["at"] < LOCAL_MAX_AGE):
            return
        LOCAL["busy"] = True

    def work():
        try:
            clones = scan_local(load_config())
            with LOCAL_LOCK:
                LOCAL["clones"], LOCAL["at"] = clones, time.time()
        finally:
            LOCAL["busy"] = False
    threading.Thread(target=work, daemon=True).start()


# ---------------------------------------------------------------- API

def collect(force=False):
    """force: a full refresh (Vernieuwen): rescan local clones, recheck every site."""
    cfg = load_config()
    refresh_local(force=force)
    if force:
        URL_CACHE.clear()
    result = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "login": None, "repos": [], "local_only": [], "error": None,
              "scan_roots": cfg["scan_roots"],
              "local_busy": LOCAL["busy"],
              "local_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(LOCAL["at"])) if LOCAL["at"] else None}
    with ThreadPoolExecutor(max_workers=2) as ex:
        gh_future = ex.submit(fetch_github)
        netlify = ex.submit(fetch_netlify).result()
        try:
            result["login"], repos = gh_future.result()
        except Exception as e:  # not logged in, offline, ...
            result["error"] = str(e)
            repos = []
    result["netlify_available"] = netlify is not None
    result["netlify_unlinked"] = attach_sites(repos, netlify)
    local = LOCAL["clones"] or []

    hide = {h.lower() for h in cfg["hide"]}
    by_slug = {}
    for c in local:
        if c["slug"]:
            by_slug.setdefault(c["slug"], []).append(c)
    seen = set()
    for r in repos:
        if r["name"].lower() in hide:
            continue
        r["clones"] = by_slug.get(r["name"].lower(), [])
        seen.add(r["name"].lower())
        result["repos"].append(r)
    # Local clones whose GitHub repo did not come back (other owner, no remote, ...)
    result["local_only"] = [c for c in local if (c["slug"] or "") not in seen
                            and (c["slug"] or "") not in hide]
    return result


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/repos"):
            body = json.dumps(collect(force="refresh=1" in self.path)).encode()
            ctype = "application/json"
        elif self.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                body = f.read()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if "--json" in sys.argv:  # quick check from the terminal
        LOCAL["clones"], LOCAL["at"] = scan_local(load_config()), time.time()
        print(json.dumps(collect(), indent=2))
        sys.exit(0)
    refresh_local(force=True)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        # Already running (e.g. started earlier): just open it.
        print("Repo monitor draait al op http://localhost:%d - wordt geopend." % PORT)
        subprocess.run(["open", "http://localhost:%d" % PORT])
        sys.exit(0)
    print("Repo monitor on http://localhost:%d  (Ctrl+C to stop)" % PORT)
    if "--no-open" not in sys.argv:
        threading.Timer(1.0, lambda: subprocess.run(["open", "http://localhost:%d" % PORT])).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
