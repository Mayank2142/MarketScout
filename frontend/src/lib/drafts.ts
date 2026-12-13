import { createContext, useContext, useState } from "react";

// PrivateWorkspace replaces this map at sign-out. Never write hiring drafts to browser storage.
export const DraftContext = createContext<Map<string, unknown> | null>(null);

export function useDraft<T>(key: string, initial: T) {
  const cache = useContext(DraftContext);
  const [value, setValue] = useState<T>(() => (cache?.get(key) as T | undefined) ?? initial);
  function update(next: T) {
    cache?.set(key, next);
    setValue(next);
  }
  function clear() {
    cache?.delete(key);
    setValue(initial);
  }
  return [value, update, clear] as const;
}
