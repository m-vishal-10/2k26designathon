import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/services/api";

/** Minimal data-fetching hook with reload support. */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      setData(await fnRef.current());
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, loading, reload: load, setData };
}

/** Poll a function on an interval while `active` is true. */
export function usePolling(fn: () => void | Promise<void>, intervalMs: number, active: boolean) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    const tick = async () => {
      if (cancelled) return;
      await ref.current();
      if (!cancelled) timer = window.setTimeout(tick, intervalMs);
    };
    let timer = window.setTimeout(tick, intervalMs);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [intervalMs, active]);
}

const imageCache = new Map<string, string>();

/** Evidence files require the reviewer token, so fetch them as blobs. */
export function useAuthedImage(documentId: string | null | undefined) {
  const [url, setUrl] = useState<string | null>(documentId ? imageCache.get(documentId) ?? null : null);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!documentId) {
      setUrl(null);
      return;
    }
    const cached = imageCache.get(documentId);
    if (cached) {
      setUrl(cached);
      return;
    }
    let alive = true;
    api
      .file(documentId)
      .then((blob) => {
        const u = URL.createObjectURL(blob);
        imageCache.set(documentId, u);
        if (alive) setUrl(u);
      })
      .catch(() => alive && setError(true));
    return () => {
      alive = false;
    };
  }, [documentId]);
  return { url, error };
}
