import type { DocumentSummary } from '../types/sbom';

export const SHORT_SHA_LENGTH = 7;

export function shortSha(sha: string): string {
  return sha.slice(0, SHORT_SHA_LENGTH);
}

export function formatDate(iso: string): string {
  return iso.slice(0, 10);
}

export function licenseName(entry: Record<string, unknown>): string {
  return typeof entry.name === 'string' ? entry.name : 'unknown';
}

export function licenseLabel(entry: Record<string, unknown>): string {
  return `${licenseName(entry)} (${Number(entry.count ?? 0)})`;
}

export function documentLabel(doc: DocumentSummary): string {
  return `${doc.component} / ${doc.environment}`;
}
