import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '@/test/setup';
import SbomPolicyExceptions from '../SbomPolicyExceptions';
import { WIDGET_REGISTRY } from '../index';
import type { PolicyException, PolicyFinding } from '@/modules/sbom/types/sbom';

function exception(overrides: Partial<PolicyException>): PolicyException {
  return {
    id: 'e1',
    project_id: 'p1',
    project_name: 'Alpha',
    rule: 'openssl_1',
    subject: 'openssl',
    reason: 'Vendor patch pending',
    compensating_measures: 'Network isolation',
    requested_by_id: 'u1',
    requested_by_name: 'Requester',
    requested_at: '2026-11-01T10:00:00Z',
    status: 'approved',
    decided_by_id: 'u2',
    decided_by_name: 'Approver',
    decided_at: '2026-11-02T10:00:00Z',
    decision_note: null,
    expires_at: '2027-03-01T00:00:00Z',
    active: true,
    ...overrides,
  };
}

function finding(id: string, status: PolicyFinding['status']): PolicyFinding {
  return {
    id,
    project_id: 'p1',
    project_name: 'Alpha',
    rule: 'openssl_1',
    subject: 'openssl',
    detected_version: null,
    locations: [],
    source: 'deployed',
    status,
    first_detected_at: '2026-11-01T10:00:00Z',
    deadline_at: '2026-11-08T10:00:00Z',
    days_left: 1,
    exception_id: null,
  };
}

describe('SbomPolicyExceptions', () => {
  it('is registered as a widget', () => {
    expect(WIDGET_REGISTRY.sbom_policy_exceptions).toBeDefined();
  });

  it('lists the active exception before the expired one and summarises findings', async () => {
    server.use(
      http.get('/api/sbom/policy/findings', () =>
        HttpResponse.json([
          finding('a', 'open'),
          finding('b', 'overdue'),
          finding('c', 'overdue'),
          finding('d', 'excepted'),
        ]),
      ),
      http.get('/api/sbom/policy/exceptions', () =>
        HttpResponse.json([
          exception({
            id: 'x1',
            subject: 'expired-lib',
            active: false,
            expires_at: '2026-10-01T00:00:00Z',
          }),
          exception({ id: 'x2', subject: 'active-lib' }),
          exception({
            id: 'x3',
            subject: 'rejected-lib',
            status: 'rejected',
            active: false,
            expires_at: null,
          }),
        ]),
      ),
    );
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <SbomPolicyExceptions nodeId="n" isEditor={false} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText('1 open, 2 overdue, 1 excepted')).toBeInTheDocument();
    const rows = (await screen.findAllByRole('row')).slice(1);
    expect(rows[0]).toHaveTextContent('active-lib');
    expect(rows[1]).toHaveTextContent('expired-lib');
    expect(rows[2]).toHaveTextContent('rejected-lib');
  });
});
