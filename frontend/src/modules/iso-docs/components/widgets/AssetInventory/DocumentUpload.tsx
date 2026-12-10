import { useRef } from 'react';
import { ExternalLink, FileText, Upload } from 'lucide-react';
import { Input } from '@/shared/components/ui/input';
import { useUploadMovementDocument } from '../../../hooks/useAssetInventory';
import type { MovementResponse } from '../../../types/assetInventory';
import { ATTACHMENT_ACCEPT } from '../../../utils/attachments';
import { safeHref } from '../../../utils/safeHref';
import { errorDetail } from './utils';

interface DocumentFileInputProps {
  readonly id: string;
  readonly onChange: (file: File | null) => void;
}

export function DocumentFileInput({ id, onChange }: DocumentFileInputProps): JSX.Element {
  return (
    <Input
      id={id}
      type="file"
      accept={ATTACHMENT_ACCEPT}
      onChange={(e) => onChange(e.target.files?.[0] ?? null)}
    />
  );
}

interface MovementDocumentProps {
  readonly movement: MovementResponse;
  readonly isEditor: boolean;
}

export function MovementDocument({ movement, isEditor }: MovementDocumentProps): JSX.Element | null {
  const upload = useUploadMovementDocument();
  const inputRef = useRef<HTMLInputElement>(null);
  const legacyHref = movement.file ? null : safeHref(movement.document);
  const hasDocument = Boolean(movement.file || legacyHref || movement.document);

  if (!hasDocument && !isEditor) return null;

  return (
    <span className="inline-flex items-center gap-2 shrink-0">
      {movement.file && (
        <a
          href={movement.file.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary hover:underline max-w-48"
          title={movement.file.filename}
        >
          <FileText className="h-3 w-3 shrink-0" />
          <span className="truncate">{movement.file.filename}</span>
        </a>
      )}
      {legacyHref && (
        <a
          href={legacyHref}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary hover:underline"
        >
          Document
          <ExternalLink className="h-3 w-3" />
        </a>
      )}
      {!movement.file && !legacyHref && movement.document && (
        <span className="text-muted-foreground break-all">{movement.document}</span>
      )}
      {isEditor && (
        <>
          <input
            ref={inputRef}
            type="file"
            accept={ATTACHMENT_ACCEPT}
            className="hidden"
            aria-label={`Upload document for movement on ${movement.date}`}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate({ movementId: movement.row_id, file });
              e.target.value = '';
            }}
          />
          <button
            type="button"
            className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground disabled:opacity-50"
            onClick={() => inputRef.current?.click()}
            disabled={upload.isPending}
            title={hasDocument ? 'Replace document' : 'Upload document'}
          >
            <Upload className="h-3.5 w-3.5" />
            {upload.isPending && <span className="text-xs">Uploading…</span>}
          </button>
          {upload.isError && (
            <span className="text-xs text-destructive">
              {errorDetail(upload.error, 'Upload failed')}
            </span>
          )}
        </>
      )}
    </span>
  );
}
