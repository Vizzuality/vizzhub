import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { InlineCell } from '../InlineCell';
import type { ColumnDef, RegistryAttachment } from '../../types/registry';

const EVIDENCE: ColumnDef = { key: 'e', label: 'Evidences', type: 'attachment', required: false };

function attachment(id: string, filename: string): RegistryAttachment {
  return {
    id,
    row_id: 'row-1',
    node_id: 'node-1',
    field_key: 'e',
    filename,
    s3_key: `attachments/${filename}`,
    url: `https://cdn.example/${filename}`,
    content_type: 'image/jpeg',
    size_bytes: 100,
    uploaded_by_id: null,
    created_at: '2026-11-30T12:50:00Z',
  };
}

const FILES = [attachment('a1', 'abm.webp'), attachment('a2', 'lock.jpg'), attachment('a3', 'mdm.jpg')];

describe('InlineCell attachment column', () => {
  it('lists every file uploaded to the cell', () => {
    render(<InlineCell value={undefined} col={EVIDENCE} isEditor={false} onSave={vi.fn()} attachments={FILES} />);

    expect(screen.getAllByRole('link').map((a) => a.textContent)).toEqual([
      'abm.webp',
      'lock.jpg',
      'mdm.jpg',
    ]);
  });

  it('lets editors add another file and remove a specific one', async () => {
    const onDelete = vi.fn();
    render(
      <InlineCell
        value={undefined}
        col={EVIDENCE}
        isEditor
        onSave={vi.fn()}
        attachments={FILES}
        onUploadAttachment={vi.fn()}
        onDeleteAttachment={onDelete}
      />,
    );

    expect(screen.getByTitle('Upload file')).toBeInTheDocument();
    await userEvent.click(screen.getAllByTitle('Remove attachment')[1]);
    expect(onDelete).toHaveBeenCalledWith('a2');
  });

  it('keeps showing a link typed before the column became an upload', () => {
    render(
      <InlineCell
        value="https://drive.example.com/file"
        col={EVIDENCE}
        isEditor={false}
        onSave={vi.fn()}
        attachments={[]}
      />,
    );

    expect(screen.getByRole('link', { name: /link/i })).toHaveAttribute(
      'href',
      'https://drive.example.com/file',
    );
  });

  it('never turns a non-http legacy value into a link', () => {
    render(
      <InlineCell
        value="javascript:alert(1)"
        col={EVIDENCE}
        isEditor={false}
        onSave={vi.fn()}
        attachments={[]}
      />,
    );

    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});
