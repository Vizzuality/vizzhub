import { useState, useCallback, useMemo, useRef, useEffect } from 'react';
import { Plus, Download, Upload, Settings, Trash2, ChevronLeft, ChevronRight, Paperclip, ArrowUp, ArrowDown, Columns3, CheckCircle2, AlertCircle, X, Expand, Copy, Info } from 'lucide-react';
import { AxiosError } from 'axios';
import { Link } from 'react-router-dom';
import { Button } from '@/shared/components/ui/button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/shared/components/ui/select';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/shared/components/ui/alert-dialog';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/shared/components/ui/dropdown-menu';
import MDEditor from '@uiw/react-md-editor';
import { InlineCell } from './InlineCell';
import { RegistryRowDialog } from './RegistryRowDialog';
import { RegistryTypeDialog } from './RegistryTypeDialog';
import { useRegistryType, useUpdateRegistryType, useUpdateColumnVisibility } from '../hooks/useRegistryTypes';
import {
  useRegistryYears,
  useRegistryRows,
  useCreateRegistryRow,
  useUpdateRegistryRow,
  useDeleteRegistryRow,
  useExportRegistry,
  useExportToDrive,
  useImportCsv,
  useCopyYear,
} from '../hooks/useRegistryRows';
import { useDriveExportStatus } from '../hooks/useDriveExport';
import { useIsoDocMetadata } from '../hooks/useIsoDocMetadata';
import { useUploadAttachment, useDeleteAttachment } from '../hooks/useRegistryAttachments';
import type { RegistryRow, ColumnDef } from '../types/registry';

interface RegistryViewProps {
  readonly nodeId: string;
  readonly registryTypeId: string;
  readonly isEditor: boolean;
  readonly headerSlot?: React.ReactNode;
}

const CURRENT_YEAR = new Date().getFullYear();

const ASSET_INVENTORY_WIDGET_URL = '/iso/docs?page=asset-inventory-devices';

const YEAR_OPTIONS: number[] = Array.from(
  { length: 12 },
  (_, i) => CURRENT_YEAR + 1 - i,
);

type SortDir = 'asc' | 'desc';

function toSortableString(v: unknown): string {
  if (typeof v === 'string') return v;
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  return JSON.stringify(v) ?? '';
}

function compareValues(a: unknown, b: unknown, dir: SortDir): number {
  const aNull = a === null || a === undefined || a === '';
  const bNull = b === null || b === undefined || b === '';
  if (aNull && bNull) return 0;
  if (aNull) return 1;
  if (bNull) return -1;

  const aNum = Number(a);
  const bNum = Number(b);
  if (!Number.isNaN(aNum) && !Number.isNaN(bNum)) {
    return dir === 'asc' ? aNum - bNum : bNum - aNum;
  }

  const aStr = toSortableString(a);
  const bStr = toSortableString(b);
  const cmp = aStr.localeCompare(bStr, undefined, { sensitivity: 'base', numeric: true });
  return dir === 'asc' ? cmp : -cmp;
}

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof AxiosError) {
    const detail = err.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg ?? d).join('; ');
  }
  return fallback;
}

interface LightboxShellProps {
  readonly title: string;
  readonly onClose: () => void;
  readonly children: React.ReactNode;
}

function LightboxShell({ title, onClose, children }: LightboxShellProps): JSX.Element {
  const backdropRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent): void => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
    };
    const handleClick = (e: MouseEvent): void => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    document.addEventListener('keydown', handleKey);
    const backdrop = backdropRef.current;
    backdrop?.addEventListener('click', handleClick);
    return () => {
      document.removeEventListener('keydown', handleKey);
      backdrop?.removeEventListener('click', handleClick);
    };
  }, [onClose]);

  return (
    <div
      ref={backdropRef}
      className="fixed inset-0 z-50 bg-background/80 backdrop-blur-sm flex items-start justify-center overflow-y-auto"
    >
      <div
        ref={panelRef}
        className="relative w-full max-w-2xl mx-4 my-8 bg-background border rounded-lg shadow-lg"
      >
        <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-4 border-b bg-background rounded-t-lg">
          <h3 className="font-semibold text-lg">{title}</h3>
          <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}

interface RowLightboxProps {
  readonly row: RegistryRow;
  readonly rowIndex: number;
  readonly columns: ColumnDef[];
  readonly isEditor: boolean;
  readonly onSave: (key: string, value: unknown) => void;
  readonly onUploadAttachment: (fieldKey: string, file: File) => void;
  readonly onDeleteAttachment: (attachmentId: string) => void;
  readonly onClose: () => void;
}

function RowLightbox({ row, rowIndex, columns, isEditor, onSave, onUploadAttachment, onDeleteAttachment, onClose }: RowLightboxProps): JSX.Element {
  return (
    <LightboxShell title={`Row #${rowIndex}`} onClose={onClose}>
      <div className="px-6 py-5 space-y-4">
        {columns.map((col) => {
          const cellAttachments = col.type === 'attachment'
            ? row.attachments.filter((a) => a.field_key === col.key)
            : [];
          return (
            <div key={col.key}>
              <dt className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">{col.label}</dt>
              <dd className="text-sm">
                <InlineCell
                  value={row.data[col.key]}
                  col={col}
                  isEditor={isEditor}
                  onSave={onSave}
                  attachments={cellAttachments}
                  onUploadAttachment={onUploadAttachment}
                  onDeleteAttachment={onDeleteAttachment}
                  wrap
                />
              </dd>
            </div>
          );
        })}
      </div>
    </LightboxShell>
  );
}

function GuidanceLightbox({ content, onClose }: { readonly content: string; readonly onClose: () => void }): JSX.Element {
  return (
    <LightboxShell title="Guidance" onClose={onClose}>
      <div className="px-6 py-5 prose prose-sm max-w-none" data-color-mode="light">
        <MDEditor.Markdown source={content} />
      </div>
    </LightboxShell>
  );
}

export function RegistryView({ nodeId, registryTypeId, isEditor: canEdit, headerSlot }: RegistryViewProps): JSX.Element {
  const { data: registryType } = useRegistryType(registryTypeId);
  // Managed registries are written only through their widget, so the raw table is read-only.
  const isManaged = registryType?.managed ?? false;
  const isEditor = canEdit && !isManaged;
  const { data: metadata } = useIsoDocMetadata(nodeId);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [yearInitialized, setYearInitialized] = useState(false);
  const [rowDialogOpen, setRowDialogOpen] = useState(false);
  const [editingRow, setEditingRow] = useState<RegistryRow | null>(null);
  const [deleteRowId, setDeleteRowId] = useState<string | null>(null);
  const [typeDialogOpen, setTypeDialogOpen] = useState(false);
  const [typeError, setTypeError] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>('asc');
  const [sortInitialized, setSortInitialized] = useState(false);
  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(new Set());
  const [visibilityInitialized, setVisibilityInitialized] = useState(false);
  const [viewingRow, setViewingRow] = useState<RegistryRow | null>(null);
  const [guidanceOpen, setGuidanceOpen] = useState(false);
  const [feedback, setFeedback] = useState<{ message: string; isError: boolean } | null>(null);

  const showFeedback = (message: string, isError = false): void => {
    setFeedback({ message, isError });
  };

  useEffect(() => {
    if (!sortInitialized && registryType?.default_sort_key) {
      setSortKey(registryType.default_sort_key);
      setSortInitialized(true);
    }
  }, [sortInitialized, registryType]);

  useEffect(() => {
    if (visibilityInitialized || !registryType?.schema) return;
    const initial = new Set(
      registryType.schema
        .filter((col) => col.hidden)
        .map((col) => col.key),
    );
    setHiddenColumns(initial);
    setVisibilityInitialized(true);
  }, [visibilityInitialized, registryType]);

  useEffect(() => {
    if (!feedback) return;
    const t = setTimeout(() => setFeedback(null), feedback.isError ? 6000 : 3000);
    return () => clearTimeout(t);
  }, [feedback]);

  const isYearly = registryType?.is_yearly ?? false;
  const { data: availableYears } = useRegistryYears(isYearly ? nodeId : null);

  useEffect(() => {
    if (yearInitialized || !isYearly) return;
    if (availableYears === undefined) return;
    const defaultYear = availableYears.length > 0 ? availableYears[0] : CURRENT_YEAR;
    setSelectedYear(defaultYear);
    setYearInitialized(true);
  }, [availableYears, isYearly, yearInitialized]);

  const resolvedYear = selectedYear ?? CURRENT_YEAR;
  const year = isYearly ? resolvedYear : undefined;

  const { data: rows = [], isLoading } = useRegistryRows(nodeId, year);
  const createRow = useCreateRegistryRow(nodeId);
  const updateRow = useUpdateRegistryRow(nodeId);
  const deleteRow = useDeleteRegistryRow(nodeId);
  const exportRegistry = useExportRegistry(nodeId);
  const exportToDrive = useExportToDrive(nodeId);
  const importCsv = useImportCsv(nodeId);
  const { data: driveStatus } = useDriveExportStatus(isEditor);
  const updateType = useUpdateRegistryType();
  const persistColumnVisibility = useUpdateColumnVisibility(registryTypeId);
  const uploadAttachment = useUploadAttachment(nodeId);
  const deleteAttachment = useDeleteAttachment(nodeId);
  const copyYear = useCopyYear(nodeId);
  const csvInputRef = useRef<HTMLInputElement>(null);
  const driveConnected = driveStatus?.connected ?? false;

  const allColumns: ColumnDef[] = registryType?.schema ?? [];
  const visibleColumns = useMemo(
    () => allColumns.filter((col) => !hiddenColumns.has(col.key)),
    [allColumns, hiddenColumns],
  );

  const sortedRows = useMemo(() => {
    if (!sortKey) return rows;
    return [...rows].sort((a, b) =>
      compareValues(a.data[sortKey], b.data[sortKey], sortDir),
    );
  }, [rows, sortKey, sortDir]);

  const currentViewingRow = useMemo(
    () => (viewingRow ? rows.find((r) => r.id === viewingRow.id) ?? null : null),
    [viewingRow, rows],
  );

  const handleSort = useCallback((key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  }, [sortKey]);

  const toggleColumn = useCallback((key: string) => {
    setHiddenColumns((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      persistColumnVisibility([...next]);
      return next;
    });
  }, [persistColumnVisibility]);

  const handleInlineSave = useCallback(
    (row: RegistryRow, key: string, value: unknown) => {
      const merged = { ...row.data, [key]: value };
      updateRow.mutate({ rowId: row.id, data: { data: merged } });
    },
    [updateRow],
  );

  const handleAddRow = useCallback(() => {
    setEditingRow(null);
    setRowDialogOpen(true);
  }, []);

  const handleOpenRowDialog = useCallback((row: RegistryRow) => {
    setEditingRow(row);
    setRowDialogOpen(true);
  }, []);

  const handleSaveRow = useCallback(
    (data: Record<string, unknown>) => {
      if (editingRow) {
        updateRow.mutate(
          { rowId: editingRow.id, data: { data } },
          { onSuccess: () => setRowDialogOpen(false) },
        );
      } else {
        createRow.mutate(
          { data, year: isYearly ? resolvedYear : undefined },
          { onSuccess: () => setRowDialogOpen(false) },
        );
      }
    },
    [editingRow, updateRow, createRow, isYearly, resolvedYear],
  );

  const handleDeleteRow = useCallback(() => {
    if (!deleteRowId) return;
    deleteRow.mutate(deleteRowId, {
      onSuccess: () => setDeleteRowId(null),
    });
  }, [deleteRowId, deleteRow]);

  const handleExport = useCallback((format: 'xlsx' | 'csv') => {
    exportRegistry.mutate({ format, year });
  }, [exportRegistry, year]);

  const handleExportToDrive = useCallback(() => {
    exportToDrive.mutate(undefined, {
      onSuccess: () => showFeedback('Exported to Google Drive'),
      onError: (err) => showFeedback(extractErrorMessage(err, 'Export to Drive failed'), true),
    });
  }, [exportToDrive]);

  const handleImportCsv = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    importCsv.mutate({ file, year }, {
      onSuccess: (data) => showFeedback(`Imported ${data.imported} rows`),
      onError: (err) => showFeedback(extractErrorMessage(err, 'CSV import failed'), true),
    });
    e.target.value = '';
  }, [importCsv, year]);

  const handleSaveType = useCallback(
    (data: { name: string; description: string | null; is_yearly: boolean; schema: ColumnDef[] }) => {
      if (!registryType) return;
      setTypeError(null);
      updateType.mutate(
        { id: registryType.id, data },
        {
          onSuccess: () => setTypeDialogOpen(false),
          onError: (err) => setTypeError(extractErrorMessage(err, 'Failed to save registry type')),
        },
      );
    },
    [registryType, updateType],
  );

  if (!registryType) {
    return <p className="text-sm text-muted-foreground">Loading registry...</p>;
  }

  return (
    <div className="flex flex-col flex-1 min-h-0 gap-4" data-registry-view>
      <div className="space-y-4 shrink-0">
        {headerSlot}
        {isManaged && (
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground" data-print-hide>
            <Info className="h-3.5 w-3.5 shrink-0" />
            Managed from
            <Link to={ASSET_INVENTORY_WIDGET_URL} className="text-primary hover:underline">
              Asset Inventory - Devices
            </Link>
          </p>
        )}
        <div className="flex items-center justify-between gap-2 flex-wrap" data-registry-toolbar>
        <div className="flex items-center gap-3">
          {isYearly && (
            <div className="flex items-center gap-1">
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setSelectedYear((y) => (y ?? CURRENT_YEAR) - 1)}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Select
                value={String(resolvedYear)}
                onValueChange={(v) => setSelectedYear(Number(v))}
              >
                <SelectTrigger className="w-[7.5rem] h-8">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {YEAR_OPTIONS.map((y) => (
                    <SelectItem key={y} value={String(y)}>
                      {y}–{y + 1}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setSelectedYear((y) => (y ?? CURRENT_YEAR) + 1)}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
          <span className="text-sm text-muted-foreground">
            {rows.length} {rows.length === 1 ? 'row' : 'rows'}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {metadata?.guidance && (
            <Button variant="outline" size="sm" onClick={() => setGuidanceOpen(true)}>
              <Info className="h-4 w-4 mr-1" />
              Guidance
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm">
                <Columns3 className="h-4 w-4 mr-1" />
                Columns
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="max-h-64 overflow-y-auto">
              {allColumns.map((col) => (
                <DropdownMenuCheckboxItem
                  key={col.key}
                  checked={!hiddenColumns.has(col.key)}
                  onCheckedChange={() => toggleColumn(col.key)}
                >
                  {col.label}
                </DropdownMenuCheckboxItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm" disabled={exportRegistry.isPending}>
                <Download className="h-4 w-4 mr-1" />
                Export
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={() => handleExport('xlsx')}>
                Export as XLSX
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => handleExport('csv')}>
                Export as CSV
              </DropdownMenuItem>
              {driveConnected && (
                <DropdownMenuItem
                  onClick={handleExportToDrive}
                  disabled={exportToDrive.isPending}
                >
                  {exportToDrive.isPending ? 'Exporting...' : 'Export to Google Drive'}
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
          {isEditor && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => csvInputRef.current?.click()}
                disabled={importCsv.isPending}
              >
                <Upload className="h-4 w-4 mr-1" />
                {importCsv.isPending ? 'Importing...' : 'Import CSV'}
              </Button>
              <input
                ref={csvInputRef}
                type="file"
                accept=".csv"
                className="hidden"
                onChange={handleImportCsv}
              />
              <Button variant="outline" size="sm" onClick={() => setTypeDialogOpen(true)}>
                <Settings className="h-4 w-4 mr-1" />
                Schema
              </Button>
              <Button size="sm" onClick={handleAddRow}>
                <Plus className="h-4 w-4 mr-1" />
                Add row
              </Button>
            </>
          )}
          {feedback && (
            <span className={`flex items-center gap-1 text-xs ${feedback.isError ? 'text-destructive' : 'text-green-600'}`}>
              {feedback.isError
                ? <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                : <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
              {feedback.message}
            </span>
          )}
        </div>
      </div>
      </div>

      {isLoading && (
        <p className="text-sm text-muted-foreground">Loading...</p>
      )}
      {!isLoading && rows.length === 0 && (
        <div className="text-center py-12 text-muted-foreground">
          <p className="text-sm">No data yet</p>
          <div className="flex items-center justify-center gap-2 mt-3">
            {isEditor && isYearly && availableYears && availableYears.length > 0 && (
              <Button
                variant="outline"
                size="sm"
                disabled={copyYear.isPending}
                onClick={() => {
                  const prev = availableYears.find((y) => y < resolvedYear);
                  if (!prev) return;
                  copyYear.mutate(
                    { sourceYear: prev, targetYear: resolvedYear },
                    {
                      onSuccess: (res) => showFeedback(`Copied ${res.copied} rows from ${prev}\u2013${prev + 1}`),
                      onError: (err) => showFeedback(
                        err instanceof AxiosError ? err.response?.data?.detail ?? 'Copy failed' : 'Copy failed',
                        true,
                      ),
                    },
                  );
                }}
              >
                <Copy className="h-4 w-4 mr-1" />
                {copyYear.isPending
                  ? 'Copying...'
                  : `Copy from ${availableYears.find((y) => y < resolvedYear)}\u2013${(availableYears.find((y) => y < resolvedYear) ?? 0) + 1}`}
              </Button>
            )}
            {isEditor && (
              <Button variant="outline" size="sm" onClick={handleAddRow}>
                <Plus className="h-4 w-4 mr-1" />
                Add first row
              </Button>
            )}
          </div>
        </div>
      )}
      {!isLoading && rows.length > 0 && (
        <div className="flex-1 min-h-0 border rounded-lg overflow-auto overscroll-contain">
          <table className="w-full text-sm">
            <thead className="sticky top-0 z-[5]">
              <tr className="border-b bg-muted">
                <th className="text-left px-3 py-2 font-medium text-muted-foreground w-10">#</th>
                {visibleColumns.map((col) => (
                  <th
                    key={col.key}
                    className="text-left px-3 py-2 font-medium text-muted-foreground whitespace-nowrap"
                    style={col.width ? { minWidth: col.width } : undefined}
                  >
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 cursor-pointer select-none hover:text-foreground transition-colors bg-transparent border-0 p-0 font-inherit text-inherit"
                      onClick={() => handleSort(col.key)}
                    >
                      {col.label}
                      {sortKey === col.key && (
                        sortDir === 'asc'
                          ? <ArrowUp className="h-3 w-3" data-print-hide />
                          : <ArrowDown className="h-3 w-3" data-print-hide />
                      )}
                    </button>
                  </th>
                ))}
                {isEditor && (
                  <th className="text-right px-3 py-2 w-10" data-print-hide />
                )}
              </tr>
            </thead>
            <tbody>
              {sortedRows.map((row, idx) => (
                <tr
                  key={row.id}
                  className="border-b last:border-b-0 hover:bg-muted/30"
                >
                  <td className="px-3 py-1.5 text-muted-foreground">
                    <div className="flex items-center gap-1">
                      {idx + 1}
                      <button
                        type="button"
                        className="text-muted-foreground hover:text-foreground"
                        onClick={() => setViewingRow(row)}
                        title="View details"
                        data-print-hide
                      >
                        <Expand className="h-3 w-3" />
                      </button>
                    </div>
                  </td>
                  {visibleColumns.map((col) => {
                    const cellAttachments = col.type === 'attachment'
                      ? row.attachments.filter((a) => a.field_key === col.key)
                      : [];
                    return (
                      <td key={col.key} className="px-3 py-1.5 max-w-xs align-top">
                        <div className="flex items-start gap-1">
                          <InlineCell
                            value={row.data[col.key]}
                            col={col}
                            isEditor={isEditor}
                            onSave={(key, value) => handleInlineSave(row, key, value)}
                            wrap
                            attachments={cellAttachments}
                            onUploadAttachment={(fieldKey, file) =>
                              uploadAttachment.mutate({ rowId: row.id, file, fieldKey })
                            }
                            onDeleteAttachment={(attachmentId) =>
                              deleteAttachment.mutate(attachmentId)
                            }
                          />
                          {col.type !== 'attachment' && row.attachments.some((a) => a.field_key === col.key) && (
                            <Paperclip className="h-3 w-3 text-muted-foreground" />
                          )}
                        </div>
                      </td>
                    );
                  })}
                  {isEditor && (
                    <td className="px-3 py-1.5 text-right" data-print-hide>
                      <div className="flex items-center justify-end gap-0.5">
                        {row.attachments.length > 0 && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-7 w-7"
                            onClick={() => handleOpenRowDialog(row)}
                            title="Attachments"
                          >
                            <Paperclip className="h-3.5 w-3.5 text-muted-foreground" />
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          onClick={() => setDeleteRowId(row.id)}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                        </Button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <RegistryRowDialog
        open={rowDialogOpen}
        onOpenChange={setRowDialogOpen}
        columns={allColumns}
        row={editingRow}
        onSave={handleSaveRow}
        isSaving={createRow.isPending}
        onUploadAttachment={
          editingRow
            ? (file) => uploadAttachment.mutate({ rowId: editingRow.id, file })
            : undefined
        }
        onDeleteAttachment={
          editingRow
            ? (id) => deleteAttachment.mutate(id)
            : undefined
        }
        isUploading={uploadAttachment.isPending}
      />

      <RegistryTypeDialog
        open={typeDialogOpen}
        onOpenChange={(v) => { if (!v) { setTypeError(null); } setTypeDialogOpen(v); }}
        registryType={registryType}
        onSave={handleSaveType}
        isSaving={updateType.isPending}
        error={typeError}
      />

      <AlertDialog open={!!deleteRowId} onOpenChange={(v) => !v && setDeleteRowId(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete row?</AlertDialogTitle>
            <AlertDialogDescription>
              This will permanently delete this row and its attachments.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={(e) => {
                e.preventDefault();
                handleDeleteRow();
              }}
            >
              {deleteRow.isPending ? 'Deleting...' : 'Delete'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {currentViewingRow && (
        <RowLightbox
          row={currentViewingRow}
          rowIndex={sortedRows.findIndex((r) => r.id === currentViewingRow.id) + 1}
          columns={allColumns}
          isEditor={isEditor}
          onSave={(key, value) => handleInlineSave(currentViewingRow, key, value)}
          onUploadAttachment={(fieldKey, file) =>
            uploadAttachment.mutate({ rowId: currentViewingRow.id, file, fieldKey })
          }
          onDeleteAttachment={(attachmentId) =>
            deleteAttachment.mutate(attachmentId)
          }
          onClose={() => setViewingRow(null)}
        />
      )}
      {guidanceOpen && metadata?.guidance && (
        <GuidanceLightbox content={metadata.guidance} onClose={() => setGuidanceOpen(false)} />
      )}
    </div>
  );
}
