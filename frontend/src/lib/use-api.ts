"use client";

import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { ApiError } from "./api";

/**
 * Mini cache de requêtes (stale-while-revalidate) basé sur useSyncExternalStore.
 * - Affiche immédiatement la dernière donnée connue en revenant sur une page.
 * - `refreshInterval` peut dépendre de la donnée (ex. tant qu'un document est en traitement).
 */

interface Entry<T> {
  data?: T;
  error?: ApiError | Error;
  validating: boolean;
}

const EMPTY: Entry<never> = Object.freeze({ validating: false }) as Entry<never>;
const store = new Map<string, Entry<unknown>>();
const listeners = new Map<string, Set<() => void>>();
const inflight = new Map<string, Promise<void>>();

function setEntry(key: string, next: Entry<unknown>) {
  store.set(key, next);
  listeners.get(key)?.forEach((l) => l());
}

function revalidate<T>(key: string, fetcher: () => Promise<T>): Promise<void> {
  const running = inflight.get(key);
  if (running) return running;
  const prev = store.get(key) ?? EMPTY;
  setEntry(key, { ...prev, validating: true });
  const p = fetcher()
    .then((data) => setEntry(key, { data, error: undefined, validating: false }))
    .catch((error: unknown) => {
      const err = error instanceof Error ? error : new Error(String(error));
      setEntry(key, { ...(store.get(key) ?? EMPTY), error: err, validating: false });
    })
    .finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

const fetchers = new Map<string, () => Promise<unknown>>();

/** Rafraîchit toutes les requêtes dont la clé commence par `prefix`. */
export function invalidate(prefix: string) {
  for (const key of Array.from(store.keys())) {
    if (!key.startsWith(prefix)) continue;
    const f = fetchers.get(key);
    if (f && listeners.get(key)?.size) void revalidate(key, f);
    else store.delete(key);
  }
}

export interface UseApiOptions<T> {
  refreshInterval?: number | ((data: T | undefined) => number | false);
}

export function useApi<T>(key: string | null, fetcher: () => Promise<T>, options: UseApiOptions<T> = {}) {
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  const subscribe = useCallback(
    (cb: () => void) => {
      if (!key) return () => {};
      let set = listeners.get(key);
      if (!set) {
        set = new Set();
        listeners.set(key, set);
      }
      set.add(cb);
      return () => {
        set.delete(cb);
      };
    },
    [key],
  );

  const entry = useSyncExternalStore(
    subscribe,
    () => (key ? ((store.get(key) as Entry<T> | undefined) ?? EMPTY) : EMPTY),
    () => EMPTY,
  ) as Entry<T>;

  useEffect(() => {
    if (!key) return;
    const run = () => fetcherRef.current();
    fetchers.set(key, run);
    void revalidate(key, run);
  }, [key]);

  const { refreshInterval } = options;
  const interval = typeof refreshInterval === "function" ? refreshInterval(entry.data) : refreshInterval;

  useEffect(() => {
    if (!key || !interval) return;
    const t = window.setInterval(() => {
      if (document.visibilityState === "visible") void revalidate(key, () => fetcherRef.current());
    }, interval);
    return () => window.clearInterval(t);
  }, [key, interval]);

  const refresh = useCallback(() => (key ? revalidate(key, () => fetcherRef.current()) : Promise.resolve()), [key]);
  const mutate = useCallback(
    (data: T) => {
      if (key) setEntry(key, { data, error: undefined, validating: false });
    },
    [key],
  );

  return {
    data: entry.data,
    error: entry.error,
    isLoading: key !== null && entry.data === undefined && !entry.error,
    isValidating: entry.validating,
    refresh,
    mutate,
  };
}
