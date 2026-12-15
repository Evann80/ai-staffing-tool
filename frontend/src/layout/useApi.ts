import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

type Result<T> = { userId: number; path: string; data?: T; error?: string };

/** Read one resource. Only expose matching data for the current role and URL. */
export function useApi<T>(userId: number, path: string | null) {
  const [result, setResult] = useState<Result<T>>();
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!path) return;
    let active = true;
    api<T>(userId, path).then(
      (data) => { if (active) setResult({ userId, path, data }); },
      (error: Error) => { if (active) setResult({ userId, path, error: error.message }); },
    );
    // Ignore slow responses when switching between users, requests or filters.
    return () => { active = false; };
  }, [userId, path, attempt]);

  const retry = useCallback(() => {
    // Keep previously loaded data visible during refreshes to avoid unmount flicker; clear only errors.
    setResult((prev) => (prev?.error ? undefined : prev));
    setAttempt((value) => value + 1);
  }, []);

  const sameUser = result?.userId === userId ? result : undefined;
  const current = sameUser?.path === path ? sameUser : undefined;
  return {
    data: current?.data,
    error: current?.error,
    loading: !!path && !current,
    previous: sameUser?.data, // Keep filter counts visible while changing queues.
    retry,
  };
}
