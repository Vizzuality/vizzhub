import { isAxiosError } from 'axios';
import type { PolicyCandidate } from '../types/sbom';

const REPLACEMENT_HINT = /\b(?:use|see)\s+(.+)$/i;

export function suggestedReplacement(candidate: PolicyCandidate): string {
  for (const signal of candidate.signals) {
    if (signal.kind !== 'deprecated' || !signal.detail) continue;
    const match = REPLACEMENT_HINT.exec(signal.detail);
    if (match) return match[1].trim();
  }
  return '';
}

export function backendError(error: unknown, fallback: string): string {
  if (isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return fallback;
}
