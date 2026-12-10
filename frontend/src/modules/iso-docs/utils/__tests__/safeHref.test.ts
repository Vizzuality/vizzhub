import { describe, it, expect } from 'vitest';
import { safeHref } from '../safeHref';

describe('safeHref', () => {
  it.each([
    ['https://docs.example.com/a', 'https://docs.example.com/a'],
    ['http://docs.example.com/a', 'http://docs.example.com/a'],
    ['  https://docs.example.com/a ', 'https://docs.example.com/a'],
  ])('accepts %s', (value, expected) => {
    expect(safeHref(value)).toBe(expected);
  });

  it.each([
    'javascript:alert(1)',
    ' JavaScript:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'vbscript:msgbox',
    '/relative/path',
    'DOC-1',
    'not a url',
    '',
    null,
  ])('rejects %s', (value) => {
    expect(safeHref(value)).toBeNull();
  });
});
