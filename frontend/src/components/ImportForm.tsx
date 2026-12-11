import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type LockFormat } from "../api/client";
import type { ImportResult } from "../api/types";
import { ErrorView } from "./StateViews";

const NAME = /^[A-Za-z0-9._-]{1,64}$/;
const MAX_BYTES = 5 * 1024 * 1024;

export function guessFormat(fileName: string): LockFormat | null {
  const f = fileName.toLowerCase();
  if (f.endsWith("cargo.lock")) return "cargo";
  if (f.endsWith("uv.lock")) return "uv";
  if (f.endsWith("poetry.lock")) return "poetry";
  if (f.endsWith(".json")) return "npm";
  if (f.endsWith(".txt")) return "pip";
  return null;
}

export function ImportForm({ readOnly, onImported }: { readOnly: boolean; onImported: (service: string) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [format, setFormat] = useState<LockFormat>("npm");
  const [localError, setLocalError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async (): Promise<ImportResult> => {
      if (!file) throw new Error("Choose a lockfile.");
      return api.importLockfile(name, format, file.name, await file.arrayBuffer());
    },
    onSuccess: async (result) => {
      // A fetch started before the import may still be queued on the server's DB thread.
      // Cancel it so invalidation starts fresh requests instead of reusing the stale one.
      await qc.cancelQueries();
      await qc.invalidateQueries();
      onImported(result.service);
    },
  });

  if (readOnly) {
    return (
      <p className="note">
        The store is open read-only. To import a lockfile, serve a copy without <code>--read-only</code> (see README).
      </p>
    );
  }

  return (
    <form
      className="import"
      onSubmit={(e) => {
        e.preventDefault();
        setLocalError(null);
        if (!NAME.test(name)) return setLocalError("Service name: letters, digits, '.', '_' or '-', up to 64.");
        if (!file) return setLocalError("Choose a lockfile.");
        if (file.size > MAX_BYTES) return setLocalError("The file is larger than 5 MiB.");
        mutation.mutate();
      }}
    >
      <label>
        Service name
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="my-api" maxLength={64} required />
      </label>
      <label>
        Lockfile
        <input
          type="file"
          accept=".json,.txt,.lock"
          onChange={(e) => {
            const f = e.target.files?.[0] ?? null;
            setFile(f);
            const g = f ? guessFormat(f.name) : null;
            if (g) setFormat(g);
          }}
        />
      </label>
      <label>
        Format
        <select value={format} onChange={(e) => setFormat(e.target.value as LockFormat)}>
          <option value="npm">npm package-lock.json (v2/v3)</option>
          <option value="pip">pinned requirements.txt</option>
          <option value="uv">uv.lock</option>
          <option value="poetry">poetry.lock</option>
          <option value="cargo">Cargo.lock</option>
        </select>
      </label>
      <button type="submit" className="primary" disabled={mutation.isPending}>
        {mutation.isPending ? "Importing…" : "Import"}
      </button>
      {localError && (
        <p className="warn" role="alert">
          {localError}
        </p>
      )}
      {mutation.isError && <ErrorView error={mutation.error} />}
      {mutation.isSuccess && (
        <p className="ok" role="status">
          {mutation.data.unchanged
            ? `${mutation.data.service} is unchanged (same file).`
            : `Imported ${mutation.data.service}: ${mutation.data.package_versions_created} package versions created (${mutation.data.package_versions} in the file), ${mutation.data.advisory_matches} advisory matches.`}
          <br />
          <span className="mono small" title={mutation.data.sha256}>
            sha256 {mutation.data.sha256.slice(0, 16)}…
          </span>
        </p>
      )}
    </form>
  );
}
