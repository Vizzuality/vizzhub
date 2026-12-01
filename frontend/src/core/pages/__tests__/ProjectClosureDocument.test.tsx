import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ProjectClosureDocument from '../ProjectClosureDocument';
import type { ClosureDocument } from '@/core/types/project';

const doc: ClosureDocument = {
  project_name: 'Atlas',
  project_code: 'NAT.ATLAS.1',
  client_name: 'Nature Org',
  project_manager_name: 'Ana Ruiz',
  start_date: '2026-01-01',
  end_date: '2026-09-30',
  closure_date: '2026-10-15',
  currency: 'euro',
  invoices: [
    { code: '2026-3T-001', milestone: 'Design', date: '2026-07-02', amount: 1500.5 },
    { code: null, milestone: 'Launch', date: '2026-09-30', amount: 2000 },
  ],
  final_invoice_date: '2026-09-30',
  signed_by: 'David González de la Cámara',
  signer_role: 'Chief Executive Officer (CEO)',
};

vi.mock('@/core/hooks/useProjects', () => ({
  useClosureDocument: () => ({ data: doc, isLoading: false, error: null }),
}));

function renderPage(): void {
  render(
    <MemoryRouter initialEntries={['/projects/p1/closure']}>
      <Routes>
        <Route path="/projects/:id/closure" element={<ProjectClosureDocument />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('ProjectClosureDocument', () => {
  it('fills the header from the project', () => {
    renderPage();
    const header = screen.getByRole('table', { name: /project/i });
    expect(within(header).getByText('Atlas')).toBeInTheDocument();
    expect(within(header).getByText('NAT.ATLAS.1')).toBeInTheDocument();
    expect(within(header).getByText('Nature Org')).toBeInTheDocument();
    expect(within(header).getByText('Ana Ruiz')).toBeInTheDocument();
    expect(within(header).getByText('2026-01-01 — 2026-09-30')).toBeInTheDocument();
    expect(within(header).getByText('2026-10-15')).toBeInTheDocument();
  });

  it('lists each invoice milestone as a validated deliverable', () => {
    renderPage();
    const rows = within(screen.getByRole('table', { name: /deliverables/i })).getAllByRole('row');
    expect(rows[1]).toHaveTextContent('Design');
    expect(rows[1]).toHaveTextContent('Delivered / Validated');
    expect(rows[1]).toHaveTextContent('Invoice 2026-3T-001');
    expect(rows[2]).toHaveTextContent('Milestone Launch');
  });

  it('shows every invoice as paid, with the final payment date', () => {
    renderPage();
    const rows = within(screen.getByRole('table', { name: /invoicing/i })).getAllByRole('row');
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent('2026-3T-001');
    expect(rows[1]).toHaveTextContent('Paid');
    expect(screen.getByText(/Final invoice paid:/).parentElement).toHaveTextContent('Yes');
    expect(screen.getByText(/Date of final invoice payment:/).parentElement).toHaveTextContent(
      '2026-09-30',
    );
  });

  it('is signed by the CEO on the closure date', () => {
    renderPage();
    expect(
      screen.getByText(
        'Reviewed and digitally signed on 2026-10-15 by David González de la Cámara',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/Chief Executive Officer \(CEO\)/)).toBeInTheDocument();
  });
});
