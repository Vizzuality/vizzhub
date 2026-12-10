import { toDisplayString } from '@/utils/formatters';
import { useState, useRef, useEffect, useCallback } from 'react';
import { Check, X, ExternalLink, Upload, Trash2, FileText, Image } from 'lucide-react';
import { Input } from '@/shared/components/ui/input';
import { Textarea } from '@/shared/components/ui/textarea';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/shared/components/ui/select';
import { Switch } from '@/shared/components/ui/switch';
import { UserPicker } from './UserPicker';
import type { ColumnDef, RegistryAttachment } from '../types/registry';
import { ATTACHMENT_ACCEPT } from '../utils/attachments';
import { safeHref } from '../utils/safeHref';

const URL_REGEX = /^https?:\/\//;

interface MdLink { start: number; end: number; text: string; href: string }

function findMdLinks(value: string): MdLink[] {
  const links: MdLink[] = [];
  let i = 0;
  while (i < value.length) {
    const open = value.indexOf('[', i);
    if (open === -1) break;
    const close = value.indexOf(']', open + 1);
    if (close === -1) break;
    if (value[close + 1] !== '(') { i = close + 1; continue; }
    const pClose = value.indexOf(')', close + 2);
    if (pClose === -1) break;
    links.push({
      start: open,
      end: pClose + 1,
      text: value.slice(open + 1, close),
      href: value.slice(close + 2, pClose),
    });
    i = pClose + 1;
  }
  return links;
}

interface InlineCellProps {
  readonly value: unknown;
  readonly col: ColumnDef;
  readonly isEditor: boolean;
  readonly onSave: (key: string, value: unknown) => void;
  readonly attachments?: readonly RegistryAttachment[];
  readonly onUploadAttachment?: (fieldKey: string, file: File) => void;
  readonly onDeleteAttachment?: (attachmentId: string) => void;
  readonly wrap?: boolean;
}

function getConditionalColor(
  value: unknown,
  ranges?: { min: number; max: number; color: string; label?: string }[],
): { color: string; label?: string } | null {
  if (!ranges || value === null || value === undefined) return null;
  const num = typeof value === 'number' ? value : Number(value);
  if (Number.isNaN(num)) return null;
  return ranges.find((r) => num >= r.min && num <= r.max) ?? null;
}

function ColorBadge({
  text,
  color,
  label,
}: Readonly<{ text: string; color: string; label?: string }>): JSX.Element {
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold"
      style={{ backgroundColor: color, color: '#fff' }}
    >
      {text}
      {label && <span className="font-normal">({label})</span>}
    </span>
  );
}

function MarkdownLinks({ value }: { readonly value: string }): JSX.Element {
  const links = findMdLinks(value);
  const parts: (string | JSX.Element)[] = [];
  let lastIndex = 0;

  for (const link of links) {
    if (link.start > lastIndex) {
      parts.push(value.slice(lastIndex, link.start));
    }
    parts.push(
      <a
        key={link.start}
        href={link.href}
        target="_blank"
        rel="noopener noreferrer"
        className="text-primary hover:underline"
        onClick={(e) => e.stopPropagation()}
      >
        {link.text}
      </a>,
    );
    lastIndex = link.end;
  }

  if (lastIndex < value.length) {
    parts.push(value.slice(lastIndex));
  }

  return <>{parts}</>;
}

function TextOrLink({
  value,
  col,
  wrap,
}: Readonly<{ value: string; col: ColumnDef; wrap?: boolean }>): JSX.Element {
  if (value.includes('](')) {
    return <span className={wrap ? 'block whitespace-pre-wrap' : 'block'}><MarkdownLinks value={value} /></span>;
  }
  const isUrl = col.type === 'url' || URL_REGEX.test(value);
  if (isUrl) {
    const isExternal = URL_REGEX.test(value);
    return (
      <a
        href={value}
        {...(isExternal ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
        className="text-primary hover:underline inline-flex items-center gap-1"
        onClick={(e) => e.stopPropagation()}
      >
        <ExternalLink className="h-3 w-3 shrink-0" />
        {col.type === 'url' ? 'Open' : 'Link'}
      </a>
    );
  }
  return <span className={wrap ? 'block whitespace-pre-wrap' : 'block truncate'}>{value}</span>;
}

function DisplayValue({
  value,
  col,
  wrap,
}: Readonly<{ value: unknown; col: ColumnDef; wrap?: boolean }>): JSX.Element {
  if (value === null || value === undefined || value === '') {
    return <span className="text-muted-foreground">-</span>;
  }
  if (col.type === 'computed') {
    const match = getConditionalColor(value, col.conditional_format);
    if (match) return <ColorBadge text={toDisplayString(value)} color={match.color} label={match.label} />;
    return <TextOrLink value={toDisplayString(value)} col={col} wrap={wrap} />;
  }
  if (col.type === 'select' && col.option_colors) {
    const str = toDisplayString(value);
    const color = col.option_colors[str];
    if (color) return <ColorBadge text={str} color={color} />;
    return <span className={wrap ? 'block whitespace-pre-wrap' : 'block truncate'}>{str}</span>;
  }
  if (col.type === 'boolean') {
    return value ? <Check className="h-4 w-4 text-green-600" /> : <X className="h-4 w-4 text-muted-foreground" />;
  }
  return <TextOrLink value={toDisplayString(value)} col={col} wrap={wrap} />;
}

function AttachmentIcon({ contentType }: { readonly contentType: string }): JSX.Element {
  if (contentType.startsWith('image/')) return <Image className="h-3.5 w-3.5 shrink-0" />;
  return <FileText className="h-3.5 w-3.5 shrink-0" />;
}

function AttachmentLink({
  attachment, canDelete, onDelete,
}: {
  readonly attachment: RegistryAttachment;
  readonly canDelete: boolean;
  readonly onDelete?: (attachmentId: string) => void;
}): JSX.Element {
  return (
    <div className="flex items-center gap-1 min-w-0">
      <a
        href={attachment.url ?? '#'}
        target="_blank"
        rel="noopener noreferrer"
        className="text-primary hover:underline inline-flex items-center gap-1 text-sm truncate"
        title={attachment.filename}
        onClick={(e) => e.stopPropagation()}
      >
        <AttachmentIcon contentType={attachment.content_type} />
        <span className="truncate max-w-[150px]">{attachment.filename}</span>
      </a>
      {canDelete && onDelete && (
        <button
          type="button"
          className="text-muted-foreground hover:text-destructive shrink-0"
          onClick={(e) => { e.stopPropagation(); onDelete(attachment.id); }}
          title="Remove attachment"
        >
          <Trash2 className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}

function AttachmentCell({
  col, value, attachments, isEditor, onUploadAttachment, onDeleteAttachment,
}: {
  readonly col: ColumnDef;
  // A column that held typed links before it became an upload keeps those links in the row data.
  readonly value: unknown;
  readonly attachments: readonly RegistryAttachment[];
  readonly isEditor: boolean;
  readonly onUploadAttachment?: (fieldKey: string, file: File) => void;
  readonly onDeleteAttachment?: (attachmentId: string) => void;
}): JSX.Element {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const canUpload = isEditor && Boolean(onUploadAttachment);
  const legacyHref = typeof value === 'string' ? safeHref(value) : null;

  if (attachments.length === 0 && !legacyHref && !canUpload) {
    return <div className="flex items-center min-h-[1.5rem]"><span className="text-muted-foreground">-</span></div>;
  }

  return (
    <div className="flex flex-col gap-1 min-h-[1.5rem] justify-center">
      {legacyHref && (
        <a
          href={legacyHref}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-primary hover:underline"
          onClick={(e) => e.stopPropagation()}
        >
          Link
          <ExternalLink className="h-3 w-3" />
        </a>
      )}
      {attachments.map((attachment) => (
        <AttachmentLink
          key={attachment.id}
          attachment={attachment}
          canDelete={isEditor}
          onDelete={onDeleteAttachment}
        />
      ))}
      {canUpload && onUploadAttachment && (
        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept={ATTACHMENT_ACCEPT}
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadAttachment(col.key, file);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-sm"
            onClick={(e) => { e.stopPropagation(); fileInputRef.current?.click(); }}
            title="Upload file"
          >
            <Upload className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}

interface EditingFieldProps {
  readonly col: ColumnDef;
  readonly value: unknown;
  readonly draft: unknown;
  readonly inputRef: React.RefObject<HTMLInputElement>;
  readonly setDraft: (v: unknown) => void;
  readonly commit: () => void;
  readonly cancel: () => void;
  readonly handleKeyDown: (e: React.KeyboardEvent) => void;
  readonly setEditing: (v: boolean) => void;
  readonly onSave: (key: string, value: unknown) => void;
}

function BooleanField({ col, draft, setDraft, setEditing, onSave }: Pick<EditingFieldProps, 'col' | 'draft' | 'setDraft' | 'setEditing' | 'onSave'>): JSX.Element {
  return (
    <Switch
      className="flex items-center"
      checked={!!draft}
      onCheckedChange={(v) => { setDraft(v); setEditing(false); onSave(col.key, v); }}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
      autoFocus
    />
  );
}

function SelectField({ col, draft, setDraft, setEditing, onSave, cancel }: Pick<EditingFieldProps, 'col' | 'draft' | 'setDraft' | 'setEditing' | 'onSave' | 'cancel'>): JSX.Element {
  return (
    <Select
      value={(draft as string) ?? ''}
      onValueChange={(v) => { setDraft(v); setEditing(false); onSave(col.key, v); }}
      open
      onOpenChange={(open) => { if (!open) cancel(); }}
    >
      <SelectTrigger
        className="h-7 text-sm min-w-[100px]"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
      >
        <SelectValue placeholder="Select..." />
      </SelectTrigger>
      <SelectContent>
        {(col.options ?? []).map((opt) => (
          <SelectItem key={opt} value={opt}>{opt}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function TextField({ draft, inputRef, setDraft, commit, cancel, handleKeyDown }: Pick<EditingFieldProps, 'draft' | 'inputRef' | 'setDraft' | 'commit' | 'cancel' | 'handleKeyDown'>): JSX.Element {
  const strVal = (draft as string) ?? '';
  if (strVal.length > 80 || strVal.includes('\n')) {
    return (
      <Textarea autoFocus className="text-sm min-h-[5rem]" value={strVal}
        onChange={(e) => setDraft(e.target.value)} onClick={(e) => e.stopPropagation()}
        onBlur={commit} onKeyDown={(e) => {
          if (e.key === 'Escape') { e.preventDefault(); cancel(); }
          e.stopPropagation();
        }} />
    );
  }
  return (
    <Input ref={inputRef} type="text" className="h-7 text-sm" value={strVal}
      onChange={(e) => setDraft(e.target.value)} onClick={(e) => e.stopPropagation()}
      onBlur={commit} onKeyDown={handleKeyDown} />
  );
}

function EditingField({
  col, value, draft, inputRef, setDraft, commit, cancel, handleKeyDown, setEditing, onSave,
}: EditingFieldProps): JSX.Element {
  switch (col.type) {
    case 'boolean':
      return <BooleanField col={col} draft={draft} setDraft={setDraft} setEditing={setEditing} onSave={onSave} />;

    case 'select':
      return <SelectField col={col} draft={draft} setDraft={setDraft} setEditing={setEditing} onSave={onSave} cancel={cancel} />;

    case 'user':
      return (
        <UserPicker
          value={(value as string) ?? null}
          defaultOpen
          onSelect={(name) => { setEditing(false); onSave(col.key, name); }}
          onCancel={cancel}
          triggerClassName="h-7 text-sm justify-between min-w-[140px]"
        />
      );

    case 'date':
      return (
        <Input ref={inputRef} type="date" className="h-7 text-sm w-36"
          value={(draft as string) ?? ''} onChange={(e) => setDraft(e.target.value || null)}
          onClick={(e) => e.stopPropagation()} onBlur={commit} onKeyDown={handleKeyDown} />
      );

    case 'number':
      return (
        <Input ref={inputRef} type="number" className="h-7 text-sm w-24"
          value={toDisplayString(draft)}
          onChange={(e) => setDraft(e.target.value ? Number(e.target.value) : null)}
          onClick={(e) => e.stopPropagation()} onBlur={commit} onKeyDown={handleKeyDown} />
      );

    default:
      return <TextField draft={draft} inputRef={inputRef} setDraft={setDraft} commit={commit} cancel={cancel} handleKeyDown={handleKeyDown} />;
  }
}

interface DisplayCellProps {
  readonly value: unknown;
  readonly col: ColumnDef;
  readonly isEditor: boolean;
  readonly wrap?: boolean;
  readonly onStartEditing: (e: React.MouseEvent) => void;
}

function DisplayCell({ value, col, isEditor, wrap, onStartEditing }: DisplayCellProps): JSX.Element {
  const editable = isEditor && col.type !== 'computed';
  return (
    <button
      type="button"
      className={`min-h-[1.5rem] flex ${wrap ? 'items-start' : 'items-center overflow-hidden'} bg-transparent border-0 p-0 text-left text-inherit font-inherit w-full ${editable ? 'cursor-text' : ''}`}
      onDoubleClick={editable ? onStartEditing : undefined}
      onKeyDown={editable ? (e) => { if (e.key === 'Enter') onStartEditing(e as unknown as React.MouseEvent); } : undefined}
    >
      <DisplayValue value={value} col={col} wrap={wrap} />
    </button>
  );
}

function useInlineEditing(
  value: unknown,
  colKey: string,
  onSave: (key: string, value: unknown) => void,
  isEditor: boolean,
): {
  editing: boolean;
  setEditing: (v: boolean) => void;
  draft: unknown;
  setDraft: (v: unknown) => void;
  inputRef: React.RefObject<HTMLInputElement>;
  commit: () => void;
  cancel: () => void;
  handleKeyDown: (e: React.KeyboardEvent) => void;
  startEditing: (e: React.MouseEvent) => void;
} {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<unknown>(value);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing && inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    }
  }, [editing]);

  const commit = useCallback(() => {
    setEditing(false);
    if (draft !== value) onSave(colKey, draft === '' ? null : draft);
  }, [draft, value, colKey, onSave]);

  const cancel = useCallback(() => { setDraft(value); setEditing(false); }, [value]);

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === 'Enter') { e.preventDefault(); commit(); }
    else if (e.key === 'Escape') { e.preventDefault(); cancel(); }
    e.stopPropagation();
  }, [commit, cancel]);

  const startEditing = useCallback((e: React.MouseEvent) => {
    if (!isEditor) return;
    e.stopPropagation();
    setDraft(value);
    setEditing(true);
  }, [isEditor, value]);

  return { editing, setEditing, draft, setDraft, inputRef, commit, cancel, handleKeyDown, startEditing };
}

export function InlineCell({
  value, col, isEditor, onSave, attachments = [], onUploadAttachment, onDeleteAttachment, wrap,
}: InlineCellProps): JSX.Element {
  const {
    editing, setEditing, draft, setDraft, inputRef,
    commit, cancel, handleKeyDown, startEditing,
  } = useInlineEditing(value, col.key, onSave, isEditor);

  if (col.type === 'attachment') {
    return <AttachmentCell col={col} value={value} attachments={attachments} isEditor={isEditor}
      onUploadAttachment={onUploadAttachment} onDeleteAttachment={onDeleteAttachment} />;
  }

  if (!editing || col.type === 'computed') {
    return <DisplayCell value={value} col={col} isEditor={isEditor} wrap={wrap} onStartEditing={startEditing} />;
  }

  return <EditingField col={col} value={value} draft={draft} inputRef={inputRef}
    setDraft={setDraft} commit={commit} cancel={cancel} handleKeyDown={handleKeyDown}
    setEditing={setEditing} onSave={onSave} />;
}
