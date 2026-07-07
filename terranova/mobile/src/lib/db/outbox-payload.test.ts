import { buildPhotoPayload, buildResolvePayload } from './outbox-payload';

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
});

describe('buildPhotoPayload', () => {
  it('wraps the local file uri', () => {
    expect(buildPhotoPayload('file:///photos/a.jpg')).toEqual({
      localUri: 'file:///photos/a.jpg',
    });
  });
});
