const SAFE_LINK_PROTOCOLS = new Set(['http:', 'https:']);

// Registry text can hold anything, so only real http(s) URLs become links.
export function safeHref(value: string | null): string | null {
  const trimmed = value?.trim();
  if (!trimmed) return null;
  try {
    return SAFE_LINK_PROTOCOLS.has(new URL(trimmed).protocol) ? trimmed : null;
  } catch {
    return null;
  }
}
