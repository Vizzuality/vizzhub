import type { ColumnDef } from '../types/registry';

const COLUMN_TYPES: ReadonlySet<string> = new Set([
  'string',
  'number',
  'date',
  'boolean',
  'select',
  'user',
  'computed',
  'attachment',
  'url',
]);

const KEY_PATTERN = /^[a-z][a-z0-9_]*$/;

export const SCHEMA_TEMPLATE = JSON.stringify(
  [
    { key: 'title', label: 'Title', type: 'string', required: true },
    { key: 'status', label: 'Status', type: 'select', options: ['Open', 'Closed'], required: true },
    { key: 'due_date', label: 'Due Date', type: 'date', required: false },
  ],
  null,
  2,
);

export type SchemaParseResult = { columns: ColumnDef[] } | { error: string };

function columnError(value: unknown): string | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return 'must be an object';
  }
  const c = value as Record<string, unknown>;
  if (typeof c.key !== 'string' || !KEY_PATTERN.test(c.key)) {
    return '"key" must be lowercase snake_case starting with a letter';
  }
  if (typeof c.label !== 'string' || !c.label.trim()) return '"label" is required';
  if (typeof c.type !== 'string' || !COLUMN_TYPES.has(c.type)) {
    return `"type" must be one of ${[...COLUMN_TYPES].join(', ')}`;
  }
  if (c.required !== undefined && typeof c.required !== 'boolean') {
    return '"required" must be true or false';
  }
  const hasOptions =
    Array.isArray(c.options) &&
    c.options.length > 0 &&
    c.options.every((o) => typeof o === 'string' && o.trim());
  if (c.type === 'select' && !hasOptions) return '"options" must list at least one value';
  return null;
}

export function parseSchemaJson(text: string): SchemaParseResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { error: 'Invalid JSON' };
  }
  if (!Array.isArray(parsed)) return { error: 'The schema must be a JSON array of columns' };
  if (parsed.length === 0) return { error: 'Add at least one column' };

  const seen = new Set<string>();
  const columns: ColumnDef[] = [];
  for (const [index, value] of parsed.entries()) {
    const error = columnError(value);
    if (error) return { error: `Column ${index + 1}: ${error}` };
    const column = value as ColumnDef;
    if (seen.has(column.key)) return { error: `Duplicate key "${column.key}"` };
    seen.add(column.key);
    columns.push({ ...column, required: column.required ?? false });
  }
  return { columns };
}

export interface KeyChanges {
  renamed: [string, string][];
  removed: string[];
}

// Mirrors _detect_column_renames in the backend: removed and added keys pair up
// by position, and a same-type pair is a rename that moves the row data.
export function detectKeyChanges(saved: ColumnDef[], next: ColumnDef[]): KeyChanges {
  const nextKeys = new Set(next.map((c) => c.key));
  const savedKeys = new Set(saved.map((c) => c.key));
  const removedCols = saved.filter((c) => !nextKeys.has(c.key));
  const addedCols = next.filter((c) => !savedKeys.has(c.key));

  const renamed: [string, string][] = [];
  const removed: string[] = [];
  removedCols.forEach((oldCol, i) => {
    const newCol = addedCols[i];
    if (newCol && newCol.type === oldCol.type) renamed.push([oldCol.key, newCol.key]);
    else removed.push(oldCol.key);
  });
  return { renamed, removed };
}
