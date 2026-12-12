"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

/** Fetch `path` (skipped when null). `reload()` refetches. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({
    loading: path !== null,
  });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (path === null) return;
    let cancelled = false;
    api<T>(path).then(
      (data) => !cancelled && setState({ data, loading: false }),
      (e: Error) => !cancelled && setState({ error: e.message, loading: false }),
    );
    return () => {
      cancelled = true;
    };
  }, [path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { ...state, reload };
}
