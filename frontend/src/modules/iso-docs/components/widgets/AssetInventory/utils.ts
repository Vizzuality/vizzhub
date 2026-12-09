import { AxiosError } from 'axios';
import type { DeviceResponse, DeviceStatus } from '../../../types/assetInventory';

export type DeviceView = 'active' | 'stored' | 'gone' | 'all';

export const GONE_STATUSES: readonly DeviceStatus[] = ['Retired', 'Sold', 'Returned'];

export const STATUS_DOT: Record<DeviceStatus, string> = {
  Active: 'bg-green-500',
  Stored: 'bg-muted-foreground',
  Retired: 'bg-red-500',
  Sold: 'bg-red-500',
  Returned: 'bg-red-500',
};

const VIEW_STATUSES: Record<DeviceView, readonly DeviceStatus[] | null> = {
  active: ['Active', 'Stored'],
  stored: ['Stored'],
  gone: GONE_STATUSES,
  all: null,
};

export function isGone(device: DeviceResponse): boolean {
  return GONE_STATUSES.includes(device.status);
}

export function parseView(raw: string): DeviceView {
  return raw in VIEW_STATUSES ? (raw as DeviceView) : 'active';
}

function matchesSearch(device: DeviceResponse, needle: string): boolean {
  return [device.holder, device.equipment_name, device.model, device.serial_number].some(
    (value) => value?.toLowerCase().includes(needle) ?? false,
  );
}

function sortRank(device: DeviceResponse): number {
  if (device.status === 'Active') return 0;
  if (device.status === 'Stored') return 1;
  return 2;
}

export function filterDevices(
  devices: readonly DeviceResponse[],
  view: DeviceView,
  query: string,
): DeviceResponse[] {
  const statuses = VIEW_STATUSES[view];
  const needle = query.trim().toLowerCase();
  return devices
    .filter((d) => statuses === null || statuses.includes(d.status))
    .filter((d) => needle === '' || matchesSearch(d, needle))
    .sort(
      (a, b) =>
        sortRank(a) - sortRank(b) ||
        (a.holder ?? '').localeCompare(b.holder ?? '', undefined, { sensitivity: 'base' }) ||
        a.equipment_name.localeCompare(b.equipment_name, undefined, { sensitivity: 'base' }),
    );
}

export function todayIso(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${now.getFullYear()}-${month}-${day}`;
}

export function errorDetail(err: unknown, fallback: string): string {
  if (err instanceof AxiosError) {
    const detail: unknown = err.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: unknown) =>
          typeof d === 'object' && d !== null && 'msg' in d ? String(d.msg) : String(d),
        )
        .join('; ');
    }
  }
  return fallback;
}

export function emptyToNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === '' ? null : trimmed;
}

const SAFE_LINK_PROTOCOLS = new Set(['http:', 'https:']);

// Document fields are free text in the registries, so only real http(s) URLs become links.
export function safeHref(value: string | null): string | null {
  const trimmed = value?.trim();
  if (!trimmed) return null;
  try {
    return SAFE_LINK_PROTOCOLS.has(new URL(trimmed).protocol) ? trimmed : null;
  } catch {
    return null;
  }
}
