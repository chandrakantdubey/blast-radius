# Seed projects

Unmodified lockfiles from public, permissively licensed projects. They are the
input of the Demo_Store (`reseed`). Each file is byte-identical to the file at
the recorded commit; verify with `sha256sum`. Machine-readable copy: `manifest.json`
(which also holds the fixed `imported_at` clock used by `reseed`: `2026-12-11T00:00:00Z`).

Allowed licenses: MIT, Apache-2.0, BSD (2/3-clause), ISC. Older tags were chosen on
purpose because they pin packages with known advisories.

| Project | URL | Source path | Ref | Commit sha | License | Retrieved | sha256 |
|---|---|---|---|---|---|---|---|
| nodegoat | https://github.com/OWASP/NodeGoat | `package-lock.json` | `master` | `c5cb68a7084e4ae7dcc60e6a98768720a81841e8` | Apache-2.0 | 2026-12-11 | `b9ed49893a9d3bcf6fe567cd38fe8168850591e0018f19d3bb0d1f80a4c2eecc` |
| pdfjs | https://github.com/mozilla/pdf.js | `package-lock.json` | `v2.16.105` | `172ccdbe5b4b0e3f77e37749b4e87bb00a087daf` | Apache-2.0 | 2026-12-11 | `8999167cb3249d36f6be83758fe80aa9c3fa7063479ba9df5749028468808dcd` |
| couchdb-fauxton | https://github.com/apache/couchdb-fauxton | `package-lock.json` | `v1.2.9` | `5c3a2ce541c15f99ceeb426444356e5a78149f6a` | Apache-2.0 | 2026-12-11 | `bfe387e70553075cbc40018aa27c5d9cbc179e30b353fff25835314fe97c0d13` |
| warehouse | https://github.com/pypi/warehouse | `requirements/main.txt` | `main@2021-06-01` | `75061540e6ab5aae3f8758b569e926b6355abea8` | Apache-2.0 | 2026-12-11 | `9a7b0e8d4cc8a0281d2919dc39091befb5c2518603017e7efe70b369abf9cc5b` |
| defectdojo | https://github.com/DefectDojo/django-DefectDojo | `requirements.txt` | `2.0.0` | `6e0254c6c524ee65ca05a12191bfc1c5ec73453c` | BSD-3-Clause | 2026-12-11 | `5604c10ec22ccb07adebfb7d69dbbd7894cee543b6b5d31a04a04f8eaa1605df` |
| zola | https://github.com/getzola/zola | `Cargo.lock` | `v0.12.0` | `2d1c95432290478547316522d1f9219ac38e5b13` | MIT | 2026-12-11 | `63d061b997ae76d14ff1d2c51ba8421321835d1bf56dcf4f9bcf8ef16d1bbb59` |


Local path of each file: `data/seeds/<project>/<package-lock.json|requirements.txt|Cargo.lock>`.
Each file was downloaded from `https://raw.githubusercontent.com/<owner>/<repo>/<commit sha>/<source path>`.
Licenses are as reported by the GitHub repository license API and the project LICENSE file. For zola, the license was read from the LICENSE file at the recorded commit (the repository license has changed since).
