export const WILLOW_PERIOD = {start: '2026-12-01', end: '2026-12-31'};

const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];

function parseDate(value) {
  const match = /^(\d{1,2})\s+([a-z]{3})\s+(\d{4})$/i.exec(value);
  if (!match) return null;
  const [, day, name, year] = match;
  const month = months.indexOf(name.toLowerCase()) + 1;
  if (!month) return null;
  const iso = year + '-' + String(month).padStart(2, '0') + '-' + day.padStart(2, '0');
  const date = new Date(iso + 'T00:00:00Z');
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === iso ? iso : null;
}

export function checkWillowCoverage(contents) {
  const rows = contents.matchAll(/^[ \t]*Coverage:[^\r\n]*/gim);
  const match = rows.next().value;
  if (!match || !rows.next().done) return null;
  const sourceLine = match[0];
  const range = sourceLine.slice(sourceLine.indexOf(':') + 1).trim().split(/\s+to\s+/i);
  if (range.length !== 2) return null;
  const [start, end] = range.map(parseDate);
  if (!start || !end || start > end) return null;
  return {
    start,
    end,
    coversExpected: start <= WILLOW_PERIOD.start && end >= WILLOW_PERIOD.end,
    sourceLine,
    lineNumber: contents.slice(0, match.index).split(/\r\n|\r|\n/).length,
  };
}
