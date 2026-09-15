import { getTableColumns } from 'drizzle-orm';

import { CREATE_STATEMENTS, SCHEMA_VERSION } from './bootstrap';
import { defects, inspections, outbox, sites, syncMeta } from './schema';

/** The DDL in bootstrap.ts and the Drizzle schema in schema.ts are two
 * hand-written copies of the same thing. Every Drizzle query names columns
 * from schema.ts; SQLite has only the columns the DDL created. A column added
 * to one and not the other fails on the phone, at runtime, on the first query
 * that touches it — after the build was green. This pins them together. */

function ddlColumns(table: string): string[] {
  const stmt = CREATE_STATEMENTS.find((s) =>
    new RegExp(`CREATE TABLE IF NOT EXISTS ${table} \\(`).test(s),
  );
  if (!stmt) throw new Error(`no CREATE TABLE for ${table}`);
  const body = stmt.slice(stmt.indexOf('(') + 1, stmt.lastIndexOf(')'));
  return body
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l.length > 0)
    .map((l) => l.split(/\s+/)[0]);
}

function schemaColumns(t: Parameters<typeof getTableColumns>[0]): string[] {
  return Object.values(getTableColumns(t)).map((c) => c.name);
}

describe.each([
  ['sites', sites],
  ['inspections', inspections],
  ['defects', defects],
  ['sync_meta', syncMeta],
  ['outbox', outbox],
] as const)('%s: DDL and Drizzle schema agree', (name, table) => {
  it('declares exactly the same column names', () => {
    expect(ddlColumns(name).sort()).toEqual(schemaColumns(table).sort());
  });
});

it('the field-assessment columns exist on the mirror (schema version 4)', () => {
  // The nine columns migration 0035 added on the server. A reader of an older
  // mirror would get undefined for all of them and every proposal would render
  // as "none" — so the version bump that drops and re-pulls the mirror is part
  // of the contract, and pinned here.
  expect(SCHEMA_VERSION).toBe(4);
  const cols = ddlColumns('defects');
  for (const c of [
    'field_assessment',
    'field_assessment_by',
    'field_assessment_at',
    'field_assessment_reason',
    'field_assessment_review',
    'field_assessment_reviewed_by',
    'field_assessment_reviewed_at',
    'dismissed_by',
    'dismissed_at',
  ]) {
    expect(cols).toContain(c);
  }
});
