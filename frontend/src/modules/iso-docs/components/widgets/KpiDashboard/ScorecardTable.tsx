import { useFocusOnMount } from '@/shared/hooks/useFocusOnMount';
import { toDisplayString } from '@/utils/formatters';
import { useState } from 'react';
import { ChevronDown, ChevronRight, Plus, Trash2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '@/shared/components/ui/button';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel,
  AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from '@/shared/components/ui/alert-dialog';
import { SCORECARD_ROWS, GLOBAL_WEIGHT_KEYS, DIMENSION_DEFINITIONS, monthToDataKey } from './constants';
import { periodKey } from './useKpiDashboard';
import { AddKpiDialog } from './AddKpiDialog';
import {
  useCreateRegistryRow,
  useUpdateRegistryRow,
  useDeleteRegistryRow,
} from '../../../hooks/useRegistryRows';
import type { MonthColumn } from './types';
import type { RegistryRow } from '../../../types/registry';
import type { GlobalMetricsRecord, ScoringConfig } from '@/modules/scorecard/types';

interface ScorecardTableProps {
  readonly months: MonthColumn[];
  readonly metricsByPeriod: Map<string, GlobalMetricsRecord>;
  readonly globalWeights: ScoringConfig['global_weights'];
  readonly targets: ScoringConfig['targets'];
  readonly manualRows: RegistryRow[];
  readonly nodeId: string;
  readonly isEditor: boolean;
  readonly selectedYear: number;
}

type ScoreLevel = 0 | 1 | 2;

function scoreColor(value: number | null, level: ScoreLevel): string {
  if (value === null || level === 2) return '';
  if (value >= 80) return 'text-green-600 dark:text-green-400';
  if (value >= 60) return 'text-yellow-600 dark:text-yellow-400';
  return 'text-red-600 dark:text-red-400';
}

// One decimal hides rates like deploys per day (0.04) as 0; keep two significant digits there.
function roundForDisplay(value: number): number {
  const rounded = Math.round(value * 10) / 10;
  return rounded === 0 && value !== 0 ? Number(value.toPrecision(2)) : rounded;
}

function extractValue(
  record: GlobalMetricsRecord,
  key: string,
  level: ScoreLevel,
): number | null {
  if (level === 0) {
    const s = record.scores.score;
    if (!s || s.count === 0) return null;
    return s.value === null ? null : Math.round(s.value * 10) / 10;
  }
  if (level === 1) {
    const scores = record.scores as unknown as Record<string, { value: number | null; count: number }>;
    const entry = scores[key];
    if (!entry || entry.count === 0) return null;
    return entry.value === null ? null : Math.round(entry.value * 10) / 10;
  }
  const indicators = record.indicators as unknown as Record<string, { value: number | null; count: number }>;
  const entry = indicators[key];
  if (!entry || entry.count === 0) return null;
  return entry.value === null ? null : roundForDisplay(entry.value);
}

function getWeight(key: string, level: ScoreLevel, globalWeights: ScoringConfig['global_weights']): string {
  if (level !== 1) return '';
  const weightKey = GLOBAL_WEIGHT_KEYS[key];
  if (!weightKey) return '';
  const w = (globalWeights as Record<string, number>)[weightKey];
  return w !== undefined ? `${Math.round(w * 100)}%` : '';
}

function getTarget(key: string, level: ScoreLevel, targets: ScoringConfig['targets']): string {
  if (level <= 1) return '80';
  const t = (targets as Record<string, number | undefined>)[key];
  return t !== undefined ? String(t) : '';
}

function formatCellValue(value: unknown): string {
  if (value === null || value === undefined) return '—';
  return toDisplayString(value);
}

interface EditingCell {
  rowId: string;
  monthKey: string;
  value: string;
}

function ManualKpiMonthCell({
  row,
  month,
  editingCell,
  isEditor,
  onCellClick,
  onEditingChange,
  onSave,
  onKeyDown,
}: {
  readonly row: RegistryRow;
  readonly month: MonthColumn;
  readonly editingCell: EditingCell | null;
  readonly isEditor: boolean;
  readonly onCellClick: (rowId: string, monthKey: string, currentValue: unknown) => void;
  readonly onEditingChange: (cell: EditingCell | null) => void;
  readonly onSave: (row: RegistryRow) => void;
  readonly onKeyDown: (e: React.KeyboardEvent, row: RegistryRow) => void;
}): React.ReactElement {
  const focusOnMount = useFocusOnMount<HTMLInputElement>();
  const mKey = monthToDataKey(month.month);
  const cellValue = row.data[mKey];
  const isEditing = editingCell?.rowId === row.id && editingCell?.monthKey === mKey;

  return (
    <td
      key={`${month.year}-${month.month}`}
      className="px-2 py-2 text-center tabular-nums"
      onClick={() => onCellClick(row.id, mKey, cellValue)}
    >
      {isEditing ? (
        <input
          type="number"
          step="any"
          className="w-16 text-center border rounded px-1 py-0.5 text-sm bg-background"
          value={editingCell.value}
          onChange={(e) => onEditingChange({ ...editingCell, value: e.target.value })}
          onBlur={() => onSave(row)}
          onKeyDown={(e) => onKeyDown(e, row)}
          ref={focusOnMount}
        />
      ) : (
        <span className={cn(isEditor && 'cursor-pointer hover:text-foreground')}>
          {formatCellValue(cellValue)}
        </span>
      )}
    </td>
  );
}

export function ScorecardTable({
  months,
  metricsByPeriod,
  globalWeights,
  targets,
  manualRows,
  nodeId,
  isEditor,
  selectedYear,
}: ScorecardTableProps): React.ReactElement {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingCell, setEditingCell] = useState<EditingCell | null>(null);

  const createRow = useCreateRegistryRow(nodeId);
  const updateRow = useUpdateRegistryRow(nodeId);
  const deleteRow = useDeleteRegistryRow(nodeId);

  const visibleRows = SCORECARD_ROWS.filter((row) => {
    if (row.level !== 2) return true;
    return !collapsed.has(row.parentKey ?? '');
  });

  function toggleDimension(key: string): void {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function handleAdd(data: Record<string, unknown>): void {
    createRow.mutate(
      { data, year: selectedYear },
      { onSuccess: () => setDialogOpen(false) },
    );
  }

  function handleCellClick(rowId: string, monthKey: string, currentValue: unknown): void {
    if (!isEditor) return;
    const strValue = toDisplayString(currentValue);
    setEditingCell({ rowId, monthKey, value: strValue });
  }

  function handleCellSave(row: RegistryRow): void {
    if (!editingCell) return;
    const numericValue = editingCell.value === '' ? null : Number(editingCell.value);
    updateRow.mutate({
      rowId: row.id,
      data: { data: { ...row.data, [editingCell.monthKey]: numericValue } },
    });
    setEditingCell(null);
  }

  function handleCellKeyDown(e: React.KeyboardEvent, row: RegistryRow): void {
    if (e.key === 'Enter') handleCellSave(row);
    else if (e.key === 'Escape') setEditingCell(null);
  }

  const dimensionKeys = new Set(DIMENSION_DEFINITIONS.map((d) => d.key));

  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="border-b">
              <th className="sticky left-0 z-10 bg-background text-left px-3 py-2 font-semibold min-w-[220px]">Name</th>
              <th className="text-left px-3 py-2 font-semibold min-w-[200px]">Description</th>
              <th className="text-left px-3 py-2 font-semibold min-w-[200px]">Formula</th>
              <th className="text-center px-3 py-2 font-semibold w-16">Target</th>
              <th className="text-center px-3 py-2 font-semibold w-16">Weight</th>
              {months.map((m) => (
                <th key={`${m.year}-${m.month}`} className="text-center px-2 py-2 font-semibold min-w-[64px]">{m.label}</th>
              ))}
              {isEditor && <th className="w-10" />}
            </tr>
          </thead>
          <tbody>
            {/* Scorecard rows (read-only) */}
            {visibleRows.map((row) => {
              const isDimension = dimensionKeys.has(row.key);
              const isCollapsed = collapsed.has(row.key);
              const rowKey = row.level === 2 ? `${row.parentKey}__${row.key}` : row.key;

              return (
                <tr
                  key={rowKey}
                  className={cn('border-b hover:bg-muted/20 transition-colors', {
                    'font-bold bg-muted/30': row.level === 0,
                    'font-semibold cursor-pointer': row.level === 1,
                  })}
                  onClick={isDimension ? () => toggleDimension(row.key) : undefined}
                >
                  <td className={cn('sticky left-0 z-10 bg-background px-3 py-2', row.level === 0 && 'font-bold', row.level === 2 && 'pl-8 text-muted-foreground')}>
                    <span className="flex items-center gap-1">
                      {isDimension && (
                        <span className="shrink-0">
                          {isCollapsed ? <ChevronRight className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                        </span>
                      )}
                      {row.name}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">{row.description}</td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">{row.formula}</td>
                  <td className="px-3 py-2 text-center">{getTarget(row.key, row.level, targets)}</td>
                  <td className="px-3 py-2 text-center">{getWeight(row.key, row.level, globalWeights)}</td>
                  {months.map((m) => {
                    const record = metricsByPeriod.get(periodKey(m.year, m.month));
                    const value = record ? extractValue(record, row.key, row.level) : null;
                    return (
                      <td key={`${m.year}-${m.month}`} className={cn('px-2 py-2 text-center tabular-nums', value !== null && scoreColor(value, row.level))}>
                        {value ?? '—'}
                      </td>
                    );
                  })}
                  {isEditor && <td />}
                </tr>
              );
            })}

            {/* Manual KPI rows (editable, same columns) */}
            {manualRows.map((row) => (
              <tr key={row.id} className="border-b hover:bg-muted/20 transition-colors">
                <td className="sticky left-0 z-10 bg-background px-3 py-2 font-medium">
                  {formatCellValue(row.data.name)}
                </td>
                <td className="px-3 py-2 text-xs text-muted-foreground">
                  {formatCellValue(row.data.methodology)}
                </td>
                <td className="px-3 py-2 text-xs text-muted-foreground">
                  {formatCellValue(row.data.formula)}
                </td>
                <td className="px-3 py-2 text-center">
                  {formatCellValue(row.data.target)}
                </td>
                <td className="px-3 py-2 text-center" />
                {months.map((m) => (
                  <ManualKpiMonthCell
                    key={`${m.year}-${m.month}`}
                    row={row}
                    month={m}
                    editingCell={editingCell}
                    isEditor={isEditor}
                    onCellClick={handleCellClick}
                    onEditingChange={setEditingCell}
                    onSave={handleCellSave}
                    onKeyDown={handleCellKeyDown}
                  />
                ))}
                {isEditor && (
                  <td className="px-2 py-2 text-center">
                    <AlertDialog>
                      <AlertDialogTrigger asChild>
                        <Button size="icon" variant="ghost" className="h-6 w-6" aria-label="Delete KPI row">
                          <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                        </Button>
                      </AlertDialogTrigger>
                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>Delete KPI</AlertDialogTitle>
                          <AlertDialogDescription>
                            This will delete &quot;{toDisplayString(row.data.name ?? 'this KPI')}&quot; from the current cycle. This action cannot be undone.
                          </AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancel</AlertDialogCancel>
                          <AlertDialogAction onClick={() => deleteRow.mutate(row.id)}>
                            Delete
                          </AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {isEditor && (
        <div className="flex justify-end mt-2">
          <Button size="sm" variant="outline" onClick={() => setDialogOpen(true)}>
            <Plus className="h-4 w-4 mr-1" /> Add KPI
          </Button>
        </div>
      )}

      <AddKpiDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        onSubmit={handleAdd}
        isLoading={createRow.isPending}
      />
    </>
  );
}
