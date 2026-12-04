import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Accrual } from '@/modules/accrual/pages/Accrual';
import { accrualApi } from '@/modules/accrual/services/accrual';
import type { AccrualGridLine } from '@/modules/accrual/types/accrual';

const gridHook = vi.hoisted(() => ({ lastFilters: null as unknown }));

function makeLine(id: string, name: string, createdAt: string): AccrualGridLine {
  return {
    id,
    name,
    source: 'excel',
    excel_code: id.toUpperCase(),
    value_eur: '100.00',
    value_orig: null,
    currency: null,
    window_start: '2025-01-01',
    window_end: '2025-12-01',
    created_at: createdAt,
    projects: [],
    health: { status: 'ok', diff_eur: '0.00', diff_pct: 0 },
    data_quality_note: null,
    dates_diverged: false,
    rate: null,
    period_rate: null,
  } as AccrualGridLine;
}

function cell(lineId: string): Record<string, unknown> {
  return {
    id: `c-${lineId}`,
    line_id: lineId,
    project_id: null,
    year: 2025,
    month: 1,
    amount: '100.00',
    is_manual_override: false,
    is_frozen: false,
    frozen_at: null,
    frozen_eur_amount: null,
    source: 'excel',
    updated_at: '2025-01-01T00:00:00Z',
  };
}

vi.mock('@/modules/accrual/hooks/useAccrualGrid', () => ({
  useAccrualGrid: (filters: unknown) => {
    gridHook.lastFilters = filters;
    return {
      data: {
        lines: [
          makeLine('b', 'Beta', '2024-02-01T00:00:00Z'),
          makeLine('a', 'Alpha', '2024-01-01T00:00:00Z'),
          makeLine('z', 'Zeta (no cells)', '2024-03-01T00:00:00Z'),
        ],
        cells: [cell('a'), cell('b')],
        months: [{ year: 2025, month: 1 }],
        bounds: { min_year: 2020, max_year: 2030 },
        available_currencies: [],
      },
      isLoading: false,
      error: null,
    };
  },
}));

vi.mock('@/utils/file', () => ({ downloadBlob: vi.fn() }));

vi.mock('@/modules/accrual/hooks/useAccrualMutations', () => ({
  useAccrualMutations: () => ({
    updateCell: vi.fn(),
    failedCells: new Set(),
    errorMessage: null,
    setLineRate: vi.fn(),
  }),
}));

vi.mock('@/core/permissions', async () => {
  const actual = await vi.importActual<typeof import('@/core/permissions')>('@/core/permissions');
  return { ...actual, usePermission: () => true };
});

function renderPage(url: string, sheet = false): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Accrual sheet={sheet} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Accrual page — export and sheet window', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('reads the year range from the URL', () => {
    renderPage('/admin/accrual?year_from=2025&year_to=2025');
    expect(gridHook.lastFilters).toEqual({ year_from: 2025, year_to: 2025 });
  });

  it('exports the visible lines in display order', async () => {
    const exportSpy = vi
      .spyOn(accrualApi.cells, 'exportXlsx')
      .mockResolvedValue(new Blob(['x']));
    renderPage('/admin/accrual?year_from=2025&year_to=2025');

    await userEvent.click(screen.getByRole('button', { name: /export excel/i }));

    // Default sort is creation order; the line without cells is not on screen.
    await waitFor(() => expect(exportSpy).toHaveBeenCalledWith(2025, 2025, ['a', 'b']));
  });

  it('exports only the lines matching the search carried in the URL', async () => {
    const exportSpy = vi
      .spyOn(accrualApi.cells, 'exportXlsx')
      .mockResolvedValue(new Blob(['x']));
    renderPage('/admin/accrual?year_from=2025&year_to=2025&search=beta');

    expect(screen.getByRole('searchbox')).toHaveValue('beta');
    await userEvent.click(screen.getByRole('button', { name: /export excel/i }));

    await waitFor(() => expect(exportSpy).toHaveBeenCalledWith(2025, 2025, ['b']));
  });

  it('opens the sheet in a new window with the current filters', async () => {
    const openSpy = vi.spyOn(window, 'open').mockReturnValue(null);
    renderPage('/admin/accrual?year_from=2025&year_to=2025&issues_only=1');

    await userEvent.click(screen.getByRole('button', { name: /new window/i }));

    expect(openSpy).toHaveBeenCalledWith(
      '/admin/accrual/sheet?year_from=2025&year_to=2025&issues_only=1',
      '_blank',
      'noopener',
    );
  });

  it('sheet mode keeps editing and export but drops the new-window button', () => {
    renderPage('/admin/accrual/sheet?year_from=2025&year_to=2025', true);

    expect(screen.queryByRole('button', { name: /new window/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /export excel/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /new line/i })).toBeInTheDocument();
    expect(screen.getByText('Alpha').closest('td')).not.toHaveClass('sticky');
  });
});
