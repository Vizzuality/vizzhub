import { useMemo } from 'react';
import { useReactTable, getCoreRowModel, flexRender } from '@tanstack/react-table';
import type {
  AccrualCell as AccrualCellType,
  AccrualGridLine,
  AccrualGridMonth,
} from '@/modules/accrual/types/accrual';
import {
  buildColumns,
  computeMonthTotals,
  DEFAULT_STATIC_IDS,
  formatAmount,
  type AccrualSort,
} from '@/modules/accrual/components/AccrualGridColumns';

const ROW_HEIGHT = 36;

export interface AccrualGridProps {
  readonly lines: AccrualGridLine[];
  readonly cells: AccrualCellType[];
  readonly months: AccrualGridMonth[];
  readonly onCellChange: (lineId: string, year: number, month: number, amount: string) => void;
  readonly canEdit?: boolean;
  readonly failedCells?: ReadonlySet<string>;
  readonly onEditLine?: (lineId: string) => void;
  readonly visibleStaticIds?: readonly string[];
  readonly sort?: AccrualSort | null;
  readonly onSort?: (key: string) => void;
  readonly onRateChange?: (lineId: string, rate: string | null) => void;
  /** false = spreadsheet-style: only the header rows stick, everything scrolls sideways. */
  readonly pinColumns?: boolean;
  readonly maxHeight?: string;
}

export function AccrualGrid({
  lines,
  cells,
  months,
  onCellChange,
  canEdit = false,
  failedCells,
  onEditLine,
  visibleStaticIds = DEFAULT_STATIC_IDS,
  sort = null,
  onSort,
  onRateChange,
  pinColumns = true,
  maxHeight = 'calc(100vh - 120px)',
}: AccrualGridProps): JSX.Element {
  const columns = useMemo(
    () =>
      buildColumns(months, cells, onCellChange, canEdit, failedCells, onEditLine, {
        visibleStaticIds,
        sort,
        onSort,
        onRateChange,
      }),
    [months, cells, onCellChange, canEdit, failedCells, onEditLine, visibleStaticIds, sort, onSort, onRateChange],
  );

  const table = useReactTable({
    data: lines,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  const monthTotals = useMemo(
    () => computeMonthTotals(months, lines, cells),
    [months, lines, cells],
  );

  // Group months by year for the top header row.
  const yearGroups = useMemo(() => {
    const map = new Map<number, number>();
    for (const m of months) {
      map.set(m.year, (map.get(m.year) ?? 0) + 1);
    }
    return Array.from(map.entries());
  }, [months]);

  // Authoritative column widths consumed both by <colgroup> (forces layout)
  // and by the sticky offset math. `table-fixed` + explicit total width make
  // the column widths load-bearing — without an explicit numeric width the
  // browser falls back to max-content sizing, which lets long codes blow up
  // the first column and breaks every sticky offset downstream.
  const allColumns = table.getAllLeafColumns();
  const tableWidth = allColumns.reduce((sum, c) => sum + c.getSize(), 0);

  // The leading N columns (N = visible static columns) are pinned left. Their
  // left offsets are the running sum of the preceding sticky widths — derived
  // here rather than hardcoded, so hiding a column re-pins the rest correctly.
  const staticCount = visibleStaticIds.length;
  const stickyCount = pinColumns ? staticCount : 0;
  const stickyLabelClass = pinColumns ? 'sticky left-0 z-20' : '';
  const nameColIdx = visibleStaticIds.indexOf('name');
  const stickyOffsets = useMemo(() => {
    const offsets: number[] = [];
    let acc = 0;
    for (let i = 0; i < stickyCount; i++) {
      offsets.push(acc);
      acc += allColumns[i]?.getSize() ?? 0;
    }
    return offsets;
  }, [allColumns, stickyCount]);

  return (
    <div
      className="relative overflow-auto overscroll-x-contain rounded-lg border bg-card shadow-sm"
      style={{ maxHeight }}
      role="grid"
      aria-label="Accrual grid"
    >
      {/* border-separate (not collapse): collapsed borders and <tr> backgrounds
          are painted by the table's scrolling layer, so they lag behind the
          sticky <thead> and body rows bleed through in strips while scrolling.
          With border-separate every border/background lives on the cell and
          sticks with it — hence all bg/border classes below are on th/td. */}
      <table
        className="border-separate border-spacing-0 table-fixed text-sm"
        style={{ width: tableWidth }}
      >
        <colgroup>
          {allColumns.map((col) => (
            <col key={col.id} style={{ width: col.getSize() }} />
          ))}
        </colgroup>
        <thead className="sticky top-0 z-20">
          {/* Totals row — pinned above the column headers */}
          <tr>
            <th
              colSpan={staticCount}
              className={`${stickyLabelClass} border-b-2 bg-card px-3 py-1.5 text-left text-[11px] font-semibold uppercase tracking-wide text-muted-foreground`}
            >
              Totals (EUR)
            </th>
            {months.map((m) => (
              <th
                key={`total_${m.year}_${m.month}`}
                className="border-b-2 border-l bg-card px-2 py-1.5 text-right text-xs font-semibold tabular-nums"
              >
                {formatAmount(monthTotals.get(`${m.year}_${m.month}`) ?? 0)}
              </th>
            ))}
          </tr>
          {/* Year group row */}
          <tr>
            <th colSpan={staticCount} className={`${stickyLabelClass} bg-grid-header`} />
            {yearGroups.map(([year, count]) => (
              <th
                key={year}
                colSpan={count}
                className="border-l bg-grid-header px-1 py-1.5 text-center text-[11px] font-semibold uppercase tracking-wide text-grid-header-foreground"
              >
                {year}
              </th>
            ))}
          </tr>
          {/* Column header row */}
          {table.getHeaderGroups().map((headerGroup) => (
            <tr key={headerGroup.id}>
              {headerGroup.headers.map((header) => {
                const colIdx = header.index;
                const isSticky = colIdx < stickyCount;
                const isFirstMonth = colIdx === staticCount;
                let positionClass = 'border-l';
                if (isSticky) positionClass = 'sticky z-20';
                else if (colIdx < staticCount) positionClass = '';
                return (
                  <th
                    key={header.id}
                    className={`border-b bg-grid-header px-3 py-2 text-left text-[11px] font-semibold text-grid-header-foreground ${positionClass} ${isFirstMonth ? 'border-l-2 border-l-border' : ''}`}
                    style={{
                      width: header.getSize(),
                      left: isSticky ? stickyOffsets[colIdx] : undefined,
                    }}
                  >
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} className="group transition-colors hover:bg-muted/40">
              {row.getVisibleCells().map((cell) => {
                const colIdx = cell.column.getIndex();
                const isStatic = colIdx < staticCount;
                const isSticky = colIdx < stickyCount;
                const isNameCol = colIdx === nameColIdx;
                const isFirstMonth = colIdx === staticCount;
                return (
                  <td
                    key={cell.id}
                    className={`border-b align-middle ${
                      isStatic ? 'bg-card px-3 group-hover:bg-muted/40' : 'border-l p-0'
                    } ${isSticky ? 'sticky z-10' : ''} ${isNameCol ? 'max-w-0 overflow-hidden' : ''} ${
                      isFirstMonth ? 'border-l-2 border-l-border' : ''
                    }`}
                    style={{
                      width: cell.column.getSize(),
                      maxWidth: isNameCol ? cell.column.getSize() : undefined,
                      height: ROW_HEIGHT,
                      left: isSticky ? stickyOffsets[colIdx] : undefined,
                    }}
                  >
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
