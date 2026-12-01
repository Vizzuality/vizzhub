import { detectKeyChanges } from '../utils/schemaJson';
import type { ColumnDef } from '../types/registry';

interface SchemaKeyChangesWarningProps {
  readonly saved: ColumnDef[];
  readonly next: ColumnDef[];
}

export function SchemaKeyChangesWarning({
  saved,
  next,
}: SchemaKeyChangesWarningProps): JSX.Element | null {
  const { renamed, removed } = detectKeyChanges(saved, next);
  if (renamed.length === 0 && removed.length === 0) return null;

  return (
    <div role="alert" className="rounded-md border border-amber-500/50 p-3 text-sm space-y-2">
      {renamed.length > 0 && (
        <div>
          <p className="font-medium">Row data will move to the new key:</p>
          <ul className="list-disc pl-5 font-mono text-xs">
            {renamed.map(([from, to]) => (
              <li key={from}>
                {from} → {to}
              </li>
            ))}
          </ul>
        </div>
      )}
      {removed.length > 0 && (
        <div>
          <p className="font-medium">These columns will be removed and their data hidden:</p>
          <ul className="list-disc pl-5 font-mono text-xs">
            {removed.map((key) => (
              <li key={key}>{key}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
