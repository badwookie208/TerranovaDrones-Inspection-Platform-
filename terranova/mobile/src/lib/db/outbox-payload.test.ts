import { NOTES_MAX_LENGTH, buildPhotoPayload, buildResolvePayload } from './outbox-payload';

describe('buildResolvePayload', () => {
  it('always sets status to resolved', () => {
    expect(buildResolvePayload().status).toBe('resolved');
  });

  it('omits notes when none are given (so server notes are not overwritten)', () => {
    expect(buildResolvePayload()).toEqual({ status: 'resolved' });
    expect('notes' in buildResolvePayload()).toBe(false);
  });

  it('drops blank / whitespace-only notes', () => {
    expect(buildResolvePayload({ notes: '   ' })).toEqual({ status: 'resolved' });
    expect(buildResolvePayload({ notes: null })).toEqual({ status: 'resolved' });
  });

  it('includes and trims real notes', () => {
    expect(buildResolvePayload({ notes: '  cleaned soiling  ' })).toEqual({
      status: 'resolved',
      notes: 'cleaned soiling',
    });
  });

  it('pins the limit to the server contract, not to itself', () => {
    // Both truncation cases below derive their expectation from this constant,
    // so they stay green if it is changed to 10 — which would silently cut
    // every technician's note to 10 characters. This is the only assertion
    // tying it to the server: terranova/backend/app/schemas/defect.py,
    // DefectUpdate.notes = Field(None, max_length=4000).
    expect(NOTES_MAX_LENGTH).toBe(4000);
  });

  it('truncates a note to the server limit so the queue cannot poison itself', () => {
    // The server bounds notes at 4000 (DefectUpdate.notes). An over-long note
    // queued unbounded would come back 422 — a PERMANENT failure, which parks
    // the item and tells the technician their work was refused, for something
    // the device could have trimmed.
    const long = 'x'.repeat(NOTES_MAX_LENGTH + 500);
    const payload = buildResolvePayload({ notes: long });
    expect(payload.notes).toHaveLength(NOTES_MAX_LENGTH);
  });

  it('leaves a note at exactly the limit alone', () => {
    const exact = 'y'.repeat(NOTES_MAX_LENGTH);
    expect(buildResolvePayload({ notes: exact }).notes).toBe(exact);
  });
});

describe('buildPhotoPayload', () => {
  it('wraps the local file uri', () => {
    expect(buildPhotoPayload('file:///photos/a.jpg')).toEqual({
      localUri: 'file:///photos/a.jpg',
    });
  });
});
