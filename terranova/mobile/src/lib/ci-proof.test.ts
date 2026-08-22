/** TEMPORARY — proves the new mobile CI shard can actually go RED.
 * Removed in the next commit on this branch. */
it('fails on purpose so the shard is proven, not assumed', () => {
  expect(1).toBe(2);
});
