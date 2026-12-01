import { useState } from 'react';
import { Label } from '@/shared/components/ui/label';
import { Textarea } from '@/shared/components/ui/textarea';
import { parseSchemaJson } from '../utils/schemaJson';
import type { ColumnDef } from '../types/registry';

interface RegistrySchemaJsonEditorProps {
  /** Read once on mount; the editor owns the text from then on. */
  readonly initialColumns: ColumnDef[];
  readonly onChange: (columns: ColumnDef[]) => void;
  readonly onErrorChange: (error: string | null) => void;
  readonly error: string | null;
}

export function RegistrySchemaJsonEditor({
  initialColumns,
  onChange,
  onErrorChange,
  error,
}: RegistrySchemaJsonEditorProps): JSX.Element {
  const [text, setText] = useState(() =>
    // The API returns unset column settings as null; they add noise when copying a schema.
    JSON.stringify(initialColumns, (_key, value: unknown) => value ?? undefined, 2),
  );

  const handleChange = (value: string): void => {
    setText(value);
    const result = parseSchemaJson(value);
    if ('error' in result) {
      onErrorChange(result.error);
      return;
    }
    onErrorChange(null);
    onChange(result.columns);
  };

  return (
    <div className="space-y-2">
      <Label htmlFor="rt-schema-json" className="text-sm font-medium">
        Schema JSON
      </Label>
      <Textarea
        id="rt-schema-json"
        value={text}
        onChange={(e) => handleChange(e.target.value)}
        spellCheck={false}
        rows={18}
        className="font-mono text-xs"
      />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
