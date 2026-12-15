# Repo monitor

Local dashboard of the GitHub repositories you own, belong to via an organisation,
or collaborate on: last push, last commit on the default branch, CI status, open
issues and PRs, and the state of any local clone (uncommitted changes, unpushed
commits, no upstream).

## Websites

The *Website* column lists the sites each repo publishes, found through:

- **Netlify**: the site list from the `netlify` CLI (its own login: `netlify login`),
  matched on the linked repo or on the site id in `_publish.yml`;
- **`_publish.yml`**: sites published with `quarto publish` (Netlify, Quarto Pub, ...);
- **GitHub deployments**: GitHub Pages, Vercel and other services that report back;
- the repo's **homepage** field.

Every URL is fetched (cached 10 minutes) to show whether it is online. "loopt achter"
means the last commit on the default branch is more than a day newer than the last
deploy. Netlify sites linked to no repo are listed separately.

## Start

1. Once: `gh auth login` (the app uses the GitHub CLI's login; it stores no token).
2. Double-click `start.command`, or run `python3 server.py` and open http://localhost:8765.

Python standard library only. Stop with Ctrl+C in the terminal window.

## Settings (`config.json`, created on first run)

- `scan_roots`: folders searched for local clones (default `~/Documents`).
- `scan_depth`: how deep to search (default 5).
- `hide`: repos to leave out, as `"owner/name"`.

`git status` can be very slow in cloud-synced folders whose files are not
downloaded; after 25 s a clone shows "status onbekend". The local scan runs in the
background and is refreshed every 15 minutes or when you click *Vernieuwen*.

## Mac app

`mac/build.sh` builds **Repo Monitor.app** (Swift, WKWebView) and installs it in
`~/Applications`. The app starts `server.py` from this folder if it is not already
running, shows the dashboard in its own window, opens GitHub links in your browser,
and stops the server again when you quit. Rebuild after moving this folder.

**Vernieuwen** (the toolbar button, ⌘R, or the button in the page) is a full refresh:
GitHub and Netlify are fetched again, local clones are rescanned and every site is
checked again. A spinner in the toolbar turns until the local scan has finished.
