"""Static tracked-source dependency inventory; imports are never executed."""
import ast
import json
import subprocess
import sys
from pathlib import Path

def inventory(root):
    files = sorted(subprocess.check_output(["git","-C",str(root),"ls-files","-z","--","*.py"]).decode().strip("\0").split("\0"))
    local = {Path(p).stem for p in files} | {Path(p).parent.name for p in files if Path(p).name=="__init__.py"}
    rows=[]
    for path in files:
        tree=ast.parse((root/path).read_bytes(),filename=path)
        imports=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                imports.update((a.name.split(".")[0],False) for a in node.names)
            elif isinstance(node,ast.ImportFrom):
                imports.add(((node.module or "").split(".")[0],bool(node.level)))
        rows.append({"path":path,"imports":[{"name":n,"kind":"local" if rel or n in local else "stdlib" if n in sys.stdlib_module_names else "external_or_unresolved"} for n,rel in sorted(imports)]})
    return {"source_commit":subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip(),"python":sys.version.split()[0],"files":rows,"external_or_unresolved":sorted({i["name"] for r in rows for i in r["imports"] if i["kind"]=="external_or_unresolved"}),"limitations":"Static imports only; local names matched heuristically; no dynamic import or runtime resolution claims."}

if __name__=="__main__":
    print(json.dumps(inventory(Path(".")),sort_keys=True,indent=2))
