---
inclusion: always
---
# Security rules

- Cypher is constant text in `db/cypher.py` with `$parameters`. Never build a statement from user
  input with f-strings, `%`, `.format` or `+`. Variable-length bounds come from `PATH_QUERIES`
  keyed by a validated integer. `tests/unit/test_security.py` enforces this with an AST check.
- Validate at the API boundary: service names `^[A-Za-z0-9._-]{1,64}$`, numeric ranges with
  FastAPI `Query`/`Path` bounds, search text reduced to safe tokens before it reaches the index.
- Uploads: raw `application/octet-stream`, 5 MiB cap checked on `Content-Length` and while
  streaming, before parsing. File names are display-only; reject `..`, `/`, `\`, NUL and control
  characters. Nothing from a request becomes a file system path.
- `--read-only` rejects writes in the API (403) before the database; the store's own read-only
  mode is the second line of defense.
- Responses use the `{"error": {code, message, details}}` envelope. Never include stack traces,
  absolute paths, file content or exception text from the engine.
- Logs are JSON lines through `logging_setup.py`; pass user-supplied values through `sanitize`.
- No secrets in the repository. `.env.example` documents settings; CI runs gitleaks.
- The server binds to `127.0.0.1` by default and has no authentication. Document this rather than
  adding half an auth system.
- No runtime LLM. If one is ever added, model output must never be executed as Cypher.
