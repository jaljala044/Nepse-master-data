# Master-data dependency governance

Baseline eada8daa72dad532a770e9542dbf4fce6c507669. Existing pypdf==7.1.0 and Python 3.12 declarations unchanged.

Verified upstream tag targets and commit signature status through GitHub API:
- https://api.github.com/repos/actions/checkout/git/ref/tags/v4 -> 11d5960a326750d5838078e36cf38b85af677262 (verified commit).
- https://api.github.com/repos/actions/setup-python/git/ref/tags/v5 -> a26af69be951a213d495a4c3e4e4022e16d87065 (verified commit).

CI emits a tracked-file AST inventory and SHA-256. Static inventory does not prove dependency resolution. No production or admission changes; no schedule added. Hosted execution pending.
