import { useEffect, useRef, useState } from 'react';

const DEBOUNCE_MS = 300;

export function useDebouncedField(
  value: string,
  commit: (next: string) => void,
): [string, (next: string) => void] {
  const [local, setLocal] = useState(value);
  const commitRef = useRef(commit);
  commitRef.current = commit;
  const pendingEdit = useRef(false);

  // Follow back/forward URL changes unless the change came from this field.
  useEffect(() => {
    if (!pendingEdit.current) setLocal(value);
    pendingEdit.current = false;
  }, [value]);

  useEffect(() => {
    if (local === value) return undefined;
    const timer = setTimeout(() => {
      pendingEdit.current = true;
      commitRef.current(local);
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [local, value]);
  return [local, setLocal];
}
