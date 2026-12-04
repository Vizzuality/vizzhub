import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { server } from '@/test/setup';
import { ProjectGithubToken } from '../ProjectGithubToken';

const permission = vi.hoisted(() => ({ allowed: true }));
vi.mock('@/core/permissions', () => ({
  usePermission: () => permission.allowed,
  Action: { PROJECTS_MANAGE_SECRETS: 'projects:manage_secrets' },
}));

const URL_PATH = '/api/projects/p1/github-token';
const NOT_CONFIGURED = {
  configured: false,
  last4: null,
  expires_at: null,
  updated_at: null,
  updated_by_name: null,
};

function isoDay(offsetDays: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

function renderBlock(): void {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ProjectGithubToken projectId="p1" />
    </QueryClientProvider>,
  );
}

describe('ProjectGithubToken', () => {
  beforeEach(() => {
    permission.allowed = true;
    server.resetHandlers();
  });

  it('renders nothing and fires no request without the permission', async () => {
    permission.allowed = false;
    const called = vi.fn();
    server.use(
      http.get(URL_PATH, () => {
        called();
        return HttpResponse.json(NOT_CONFIGURED);
      }),
    );
    renderBlock();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(/GitHub token/i)).toBeNull();
    expect(called).not.toHaveBeenCalled();
  });

  it('shows Not configured', async () => {
    server.use(http.get(URL_PATH, () => HttpResponse.json(NOT_CONFIGURED)));
    renderBlock();
    expect(await screen.findByText('Not configured')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Set token' })).toBeInTheDocument();
  });

  it('sets a token and then shows the last four characters', async () => {
    let configured = false;
    let body: unknown = null;
    server.use(
      http.get(URL_PATH, () =>
        HttpResponse.json(
          configured
            ? { ...NOT_CONFIGURED, configured: true, last4: 'abcd', expires_at: isoDay(90) }
            : NOT_CONFIGURED,
        ),
      ),
      http.put(URL_PATH, async ({ request }) => {
        body = await request.json();
        configured = true;
        return HttpResponse.json({ ...NOT_CONFIGURED, configured: true, last4: 'abcd' });
      }),
    );
    const user = userEvent.setup();
    renderBlock();
    await user.click(await screen.findByRole('button', { name: 'Set token' }));
    const input = screen.getByLabelText('Token');
    expect(input).toHaveAttribute('type', 'password');
    await user.type(input, 'ghp_testtokenabcdefabcd');
    await user.type(screen.getByLabelText('Expires on (optional)'), isoDay(90));
    await user.click(screen.getByRole('button', { name: 'Save token' }));

    expect(await screen.findByText(/····abcd/)).toBeInTheDocument();
    expect(body).toEqual({ token: 'ghp_testtokenabcdefabcd', expires_at: isoDay(90) });
    expect(screen.queryByText('ghp_testtokenabcdefabcd')).toBeNull();
  });

  it('removes the token after confirmation', async () => {
    const deleted = vi.fn();
    server.use(
      http.get(URL_PATH, () =>
        HttpResponse.json({ ...NOT_CONFIGURED, configured: true, last4: 'wxyz' }),
      ),
      http.delete(URL_PATH, () => {
        deleted();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderBlock();
    await user.click(await screen.findByRole('button', { name: 'Remove' }));
    expect(deleted).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Remove token' }));
    await waitFor(() => expect(deleted).toHaveBeenCalledTimes(1));
  });

  it('shows an expired token with the Expired label', async () => {
    server.use(
      http.get(URL_PATH, () =>
        HttpResponse.json({
          ...NOT_CONFIGURED,
          configured: true,
          last4: 'abcd',
          expires_at: isoDay(-3),
        }),
      ),
    );
    renderBlock();
    expect(await screen.findByText(/Expired/)).toBeInTheDocument();
  });

  it('shows an amber state when the token expires within 14 days', async () => {
    server.use(
      http.get(URL_PATH, () =>
        HttpResponse.json({
          ...NOT_CONFIGURED,
          configured: true,
          last4: 'abcd',
          expires_at: isoDay(5),
        }),
      ),
    );
    renderBlock();
    const text = await screen.findByText(/expires/);
    expect(text.previousElementSibling).toHaveClass('bg-amber-500');
  });

  it('clears the token input after the dialog is closed', async () => {
    server.use(http.get(URL_PATH, () => HttpResponse.json(NOT_CONFIGURED)));
    const user = userEvent.setup();
    renderBlock();
    await user.click(await screen.findByRole('button', { name: 'Set token' }));
    await user.type(screen.getByLabelText('Token'), 'ghp_testtokenabcdefabcd');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await user.click(screen.getByRole('button', { name: 'Set token' }));
    expect(screen.getByLabelText('Token')).toHaveValue('');
  });

  it('shows an error when removing fails and keeps the dialog open', async () => {
    server.use(
      http.get(URL_PATH, () =>
        HttpResponse.json({ ...NOT_CONFIGURED, configured: true, last4: 'wxyz' }),
      ),
      http.delete(URL_PATH, () => HttpResponse.json({ detail: 'boom' }, { status: 500 })),
    );
    const user = userEvent.setup();
    renderBlock();
    await user.click(await screen.findByRole('button', { name: 'Remove' }));
    await user.click(await screen.findByRole('button', { name: 'Remove token' }));
    expect(await screen.findByText('Could not remove the token. Try again.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remove token' })).toBeInTheDocument();
  });
});
