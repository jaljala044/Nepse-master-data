"""Fail-closed validation of existing recovery evidence; never publishes or restores files."""
import argparse
import hashlib
import re
import subprocess
from pathlib import Path

def validate(root, expected_head, actual_head):
    if not re.fullmatch(r"[0-9a-f]{40}",expected_head) or expected_head!=actual_head:
        raise ValueError("Stale or invalid validation head")
    manifest=root/"SHA256SUMS.txt"
    if not manifest.is_file():
        raise ValueError("Missing or withdrawn manifest")
    seen=set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest,name=line.split("  ",1)
        if not re.fullmatch(r"[0-9a-f]{64}",digest) or Path(name).name!=name or name in seen or name=="SHA256SUMS.txt":
            raise ValueError("Invalid manifest entry")
        seen.add(name)
        path=root/name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing or withdrawn evidence: "+name)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError("Evidence hash mismatch: "+name)
    actual={p.name for p in root.iterdir() if p.name!="SHA256SUMS.txt"}
    if actual!=seen or not seen:
        raise ValueError("Unmanifested evidence or empty manifest")
    return seen

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--expected-head",required=True)
    args=p.parse_args()
    head=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    print("Verified existing evidence files:",len(validate(Path("evidence/agent2_recovery"),args.expected_head,head)))
