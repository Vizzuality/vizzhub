import { describe, expect, it } from 'vitest';
import { detectKeyChanges, parseSchemaJson, SCHEMA_TEMPLATE } from '../schemaJson';
import type { ColumnDef } from '../../types/registry';

const col = (key: string, type: ColumnDef['type'] = 'string'): ColumnDef => ({
  key,
  label: key,
  type,
  required: false,
});

describe('parseSchemaJson', () => {
  it('parses a valid schema and keeps extra column settings', () => {
    const result = parseSchemaJson(
      JSON.stringify([
        { key: 'owner', label: 'Owner', type: 'string', required: true, width: 200 },
        { key: 'role', label: 'Role', type: 'select', options: ['A', 'B'] },
      ]),
    );

    expect(result).toEqual({
      columns: [
        { key: 'owner', label: 'Owner', type: 'string', required: true, width: 200 },
        { key: 'role', label: 'Role', type: 'select', required: false, options: ['A', 'B'] },
      ],
    });
  });

  it('reports unreadable JSON', () => {
    expect(parseSchemaJson('[{"key": ')).toEqual({ error: expect.stringMatching(/invalid json/i) });
  });

  it('requires a non-empty array', () => {
    expect(parseSchemaJson('{}')).toEqual({ error: expect.stringMatching(/array/i) });
    expect(parseSchemaJson('[]')).toEqual({ error: expect.stringMatching(/at least one/i) });
  });

  it.each([
    [{ key: 'Owner', label: 'Owner', type: 'string' }, /column 1.*key/i],
    [{ key: 'owner', label: '', type: 'string' }, /column 1.*label/i],
    [{ key: 'owner', label: 'Owner', type: 'text' }, /column 1.*type/i],
    [{ key: 'role', label: 'Role', type: 'select' }, /column 1.*options/i],
    [{ key: 'owner', label: 'Owner', type: 'string', required: 'yes' }, /column 1.*required/i],
  ])('rejects an invalid column %j', (column, message) => {
    expect(parseSchemaJson(JSON.stringify([column]))).toEqual({
      error: expect.stringMatching(message),
    });
  });

  it('rejects duplicate keys', () => {
    expect(parseSchemaJson(JSON.stringify([col('owner'), col('owner')]))).toEqual({
      error: expect.stringMatching(/duplicate key "owner"/i),
    });
  });

  it('accepts its own template', () => {
    expect(parseSchemaJson(SCHEMA_TEMPLATE)).toHaveProperty('columns');
  });
});

describe('detectKeyChanges', () => {
  it('pairs a removed and an added key of the same type as a rename, like the backend', () => {
    const changes = detectKeyChanges(
      [col('a'), col('b'), col('when', 'date')],
      [col('a'), col('c'), col('due', 'number')],
    );

    expect(changes).toEqual({ renamed: [['b', 'c']], removed: ['when'] });
  });

  it('reports nothing when keys are unchanged', () => {
    expect(detectKeyChanges([col('a')], [col('a', 'date')])).toEqual({ renamed: [], removed: [] });
  });
});
