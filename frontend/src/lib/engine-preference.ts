"use client";

import { useSyncExternalStore } from "react";
import type { EngineInfo } from "./api";

/**
 * Moteur de génération préféré, mémorisé dans le navigateur (localStorage).
 * Aucune liste de moteurs codée en dur : tout vient de GET /engines. Si un moteur
 * devient disponible côté backend (ex. « custom » une fois le modèle déposé),
 * il devient sélectionnable sans changer le code.
 */

const KEY = "qrya.engine";
const EVENT = "qrya:engine-change";

function read(): string | null {
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function subscribe(cb: () => void) {
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) cb();
  };
  window.addEventListener("storage", onStorage);
  window.addEventListener(EVENT, cb);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(EVENT, cb);
  };
}

export function setPreferredEngine(name: string) {
  try {
    window.localStorage.setItem(KEY, name);
  } catch {
    // Stockage indisponible (navigation privée stricte) : le choix vaut pour la page en cours.
  }
  window.dispatchEvent(new Event(EVENT));
}

export function usePreferredEngine(): string | null {
  return useSyncExternalStore(subscribe, read, () => null);
}

/** Moteur réellement utilisable : la préférence si disponible, sinon le premier disponible. */
export function resolveEngine(engines: EngineInfo[] | undefined, preferred: string | null): string | null {
  const available = (engines ?? []).filter((e) => e.available);
  if (preferred && available.some((e) => e.name === preferred)) return preferred;
  return available[0]?.name ?? null;
}
