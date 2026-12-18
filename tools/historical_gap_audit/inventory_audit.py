"""D01-D10: repository and physical data inventory.

Produces evidence/historical_gap_audit_2026-12-07/historical_source_inventory.csv
plus a JSON summary embedded in historical_data_gap_audit.json inputs.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (AUDIT_WT, INPUTS, INVENTORY_SQLITE, MD_REPO, NEPSE,
                     OUT, RAW_DATA, git, read_csv, sha256_file, write_csv,
                     write_json)

DATA_EXT = {
    ".csv", ".json", ".jsonl", ".sqlite", ".sqlite3", ".db", ".duckdb",
    ".parquet", ".xls", ".xlsx", ".zip", ".tar", ".gz", ".tgz", ".7z",
    ".txt", ".pdf", ".ndjson", ".feather", ".pkl",
}
SKIP_PARTS = {".git", "__pycache__", "node_modules", ".venv", "venv"}

REPO_DIRS = [
    ("Nepse-master-data", "jaljala044/Nepse-master-data"),
    ("nepse-elite-ai-scanner-pro", "jaljala044/nepse-elite-ai-scanner-pro"),
    ("nepse-smc-data", "jaljala044/nepse-smc-data"),
    ("nepse-history-starter", "jaljala044/nepse-history-starter"),
]


def repo_branch_summary():
    """Enumerate local clones: remotes, branches, HEAD sha."""
    out = []
    for d, gh in REPO_DIRS:
        path = os.path.join(NEPSE, d)
        entry = {"local_dir": d, "github_repo": gh, "accessible": os.path.isdir(path)}
        if entry["accessible"]:
            try:
                entry["remotes"] = git(path, "remote", "-v").strip().splitlines()
                refs = git(path, "for-each-ref", "--format=%(refname:short) %(objectname)",
                           "refs/heads", "refs/remotes").strip().splitlines()
                entry["local_branches"] = [l for l in refs if not l.startswith("origin/")]
                entry["remote_branches"] = [l for l in refs if l.startswith("origin/") or l.startswith("intmirror/")]
                entry["n_branches"] = len(refs)
                entry["head"] = git(path, "rev-parse", "HEAD").strip()
            except Exception as e:  # noqa: BLE001
                entry["error"] = str(e)
        out.append(entry)
    # worktrees of the master-data repo share its object store; record them
    try:
        wts = git(MD_REPO, "worktree", "list", "--porcelain").strip().splitlines()
        cur = None
        wtree = []
        for l in wts:
            if l.startswith("worktree "):
                cur = {"path": l.split(" ", 1)[1]}
                wtree.append(cur)
            elif l.startswith("branch ") and cur is not None:
                cur["branch"] = l.split(" ", 1)[1].replace("refs/heads/", "")
            elif l == "bare" and cur is not None:
                cur["bare"] = True
        write_json(os.path.join(OUT, "git_worktrees.json"), wtree)
    except Exception as e:  # noqa: BLE001
        write_json(os.path.join(OUT, "git_worktrees.json"), {"error": str(e)})
    return out


def github_repo_status():
    """Record GitHub API accessibility observed during audit (no auth)."""
    import urllib.request
    res = {}
    for r in ["Nepse-master-data", "nepse-elite-ai-scanner-pro", "nepse-smc-data",
              "nepse-history-starter", "nepse-automation"]:
        url = f"https://api.github.com/repos/jaljala044/{r}"
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                d = json.loads(resp.read())
                res[r] = {"http": resp.status, "size_kb": d.get("size"),
                          "pushed_at": d.get("pushed_at"), "private": d.get("private"),
                          "default_branch": d.get("default_branch")}
        except Exception as e:  # noqa: BLE001
            res[r] = {"http": getattr(e, "code", None), "error": str(e),
                      "classification": "BLOCKED_EXTERNAL" if getattr(e, "code", None) in (401, 403, 404) else "ERROR"}
    return res


def file_inventory():
    """Emit per-file inventory rows from the storage-audit hash DB."""
    con = sqlite3.connect(f"file:{INVENTORY_SQLITE}?mode=ro", uri=True)
    cur = con.execute(
        "SELECT path, root, size, sha256, hashed, error, mtime FROM files"
    )
    rows = []
    n = skipped = 0
    for path, root, size, sha, hashed, err, mtime in cur:
        ext = os.path.splitext(path)[1].lower()
        parts = set(path.split(os.sep))
        if ext not in DATA_EXT or parts & SKIP_PARTS:
            skipped += 1
            continue
        repo = ""
        branch = ""
        commit = ""
        for d, gh in REPO_DIRS:
            p = os.path.join(NEPSE, d) + os.sep
            if path.startswith(p):
                repo = gh
                break
        if path.startswith(RAW_DATA + os.sep):
            repo = "local:NEPSE_RAW_DATA_archive"
        rows.append({
            "source_repository": repo or "local_filesystem",
            "source_branch": branch, "source_commit_sha": commit,
            "source_file_path": path, "file_size_bytes": size if size is not None else "",
            "sha256": sha or "", "hashed": hashed, "scan_error": err or "",
        })
        n += 1
    con.close()
    return rows, n, skipped


def staging_summary():
    """Per-directory summary of Nepse-master-data/data/staging."""
    staging = os.path.join(MD_REPO, "data", "staging")
    out = []
    if not os.path.isdir(staging):
        return out
    for name in sorted(os.listdir(staging)):
        p = os.path.join(staging, name)
        if not os.path.isdir(p):
            continue
        nfiles = 0
        nbytes = 0
        for dp, _dn, fn in os.walk(p):
            for f in fn:
                if f.startswith("._"):
                    continue
                nfiles += 1
                try:
                    nbytes += os.path.getsize(os.path.join(dp, f))
                except OSError:
                    pass
        out.append({"staging_dir": name, "files": nfiles, "bytes": nbytes})
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    repos = repo_branch_summary()
    gh = github_repo_status()
    rows, n_inv, n_skip = file_inventory()
    write_csv(os.path.join(OUT, "historical_source_inventory.csv"),
              ["source_repository", "source_branch", "source_commit_sha",
               "source_file_path", "file_size_bytes", "sha256", "hashed", "scan_error"],
              rows)
    staging = staging_summary()
    summary = {
        "audit": "D01-D10 repository and physical data inventory",
        "generated_for": "historical_gap_audit_2026-12-07",
        "admitted_records": 0,
        "github_repositories": gh,
        "local_repositories": [{k: v for k, v in r.items() if k != "remote_branches"}
                               for r in repos],
        "local_repo_branch_counts": {r["local_dir"]: r.get("n_branches") for r in repos},
        "inventory_db": {
            "path": INVENTORY_SQLITE,
            "report": os.path.join("/Volumes/Untitled 2/NEPSE/storage-audit", "inventory_report.json"),
            "scan_roots": ["/Volumes/Untitled 2/NEPSE/", "/Volumes/Untitled 2/NEPSE RAW DATA/"],
            "note": "pre-existing Agent storage audit; sha256 for 335,216/335,239 files; 23 unreadable",
        },
        "inventory_rows_emitted": n_inv,
        "inventory_rows_skipped_nondata": n_skip,
        "staging_dirs": staging,
        "unreadable_files": "see storage-audit/inventory.sqlite files.error (23 files, agent10_nsverify stubs 84B 'unreadable')",
    }
    write_json(os.path.join(OUT, "inventory_summary.json"), summary)
    print(f"repos={len(repos)} github={list(gh)} inventory_rows={n_inv} skipped={n_skip}")


if __name__ == "__main__":
    main()
