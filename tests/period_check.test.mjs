import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {checkWillowCoverage} from '../static/period-check.mjs';

test('the November source line produces a mismatch, and the bundled December file clears it', async () => {
  const november = 'Vendor renewal\r\nRecord: WL-NOV\r\nCoverage: 01 Nov 2026 to 30 Nov 2026\r\n';
  assert.deepEqual(checkWillowCoverage(november), {
    start: '2026-11-01',
    end: '2026-11-30',
    coversExpected: false,
    sourceLine: 'Coverage: 01 Nov 2026 to 30 Nov 2026',
    lineNumber: 3,
  });

  const correction = await readFile(new URL('../fixtures/willow-december-renewal.txt', import.meta.url), 'utf8');
  assert.deepEqual(checkWillowCoverage(correction), {
    start: '2026-12-01',
    end: '2026-12-31',
    coversExpected: true,
    sourceLine: 'Coverage: 01 Dec 2026 to 31 Dec 2026',
    lineNumber: 3,
  });
});

test('a range must cover the full requested period', () => {
  assert.equal(checkWillowCoverage('Coverage: 02 Dec 2026 to 31 Dec 2026').coversExpected, false);
  assert.equal(checkWillowCoverage('Coverage: 30 Nov 2026 to 03 Jan 2027').coversExpected, true);
});

test('absent, malformed, or ambiguous coverage needs manual review', () => {
  assert.equal(checkWillowCoverage('Signed on 01 Dec 2026'), null);
  assert.equal(checkWillowCoverage('Coverage: 31 Nov 2026 to 31 Dec 2026'), null);
  assert.equal(checkWillowCoverage('Coverage: 31 Dec 2026 to 01 Dec 2026'), null);
  assert.equal(checkWillowCoverage('Coverage: 01 Dec 2026 to 31 Dec 2026\nCoverage: unclear'), null);
});
