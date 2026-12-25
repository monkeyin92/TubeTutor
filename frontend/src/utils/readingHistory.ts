export interface ReadingRecord {
  courseId: string;
  playlistId?: string | null;
  playlistIndex?: number;
  courseTitle?: string;
  activeView: 'overview' | 'glossary' | 'module';
  moduleId: number | null;
  moduleIndex?: number | null;
  moduleTitle?: string;
  scrollTop: number;
  scrollPct: number;
  updatedAt: number;
}

const STORAGE_KEY = 'tubetutor-reading-history-v1';
const MAX_RECORDS = 200;

export function getAllReadingRecords(): Record<string, ReadingRecord> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return parsed as Record<string, ReadingRecord>;
  } catch {
    return {};
  }
}

export function getReadingRecord(courseId: string): ReadingRecord | null {
  if (!courseId) return null;
  const all = getAllReadingRecords();
  const rec = all[courseId];
  return rec && typeof rec === 'object' ? rec : null;
}

function writeAllRecords(map: Record<string, ReadingRecord>): void {
  try {
    const entries = Object.entries(map);
    if (entries.length > MAX_RECORDS) {
      entries.sort((a, b) => (b[1]?.updatedAt || 0) - (a[1]?.updatedAt || 0));
      const trimmed = Object.fromEntries(entries.slice(0, MAX_RECORDS));
      localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
      return;
    }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export function saveReadingRecord(record: ReadingRecord): void {
  if (!record.courseId) return;
  const all = getAllReadingRecords();
  all[record.courseId] = {
    ...record,
    scrollTop: Math.max(0, Math.round(record.scrollTop || 0)),
    scrollPct: Math.max(0, Math.min(100, Math.round(record.scrollPct || 0))),
    updatedAt: record.updatedAt || Date.now(),
  };
  writeAllRecords(all);
}

export function removeReadingRecord(courseId: string): void {
  if (!courseId) return;
  const all = getAllReadingRecords();
  if (!(courseId in all)) return;
  delete all[courseId];
  writeAllRecords(all);
}

export function removePlaylistReadingRecords(playlistId: string): void {
  if (!playlistId) return;
  const all = getAllReadingRecords();
  let changed = false;
  for (const [key, rec] of Object.entries(all)) {
    if (rec?.playlistId === playlistId) {
      delete all[key];
      changed = true;
    }
  }
  if (changed) writeAllRecords(all);
}

export function getLatestPlaylistReadingRecord(
  playlistId: string,
  records?: Record<string, ReadingRecord>
): ReadingRecord | null {
  if (!playlistId) return null;
  const all = records ?? getAllReadingRecords();
  let latest: ReadingRecord | null = null;
  for (const rec of Object.values(all)) {
    if (!rec || rec.playlistId !== playlistId) continue;
    if (!latest || (rec.updatedAt || 0) > (latest.updatedAt || 0)) {
      latest = rec;
    }
  }
  return latest;
}

export function formatReadingPositionLabel(record: ReadingRecord): string {
  const pct = record.scrollPct > 0 ? ` · ${record.scrollPct}%` : '';
  if (record.activeView === 'module' && record.moduleIndex != null) {
    return `第 ${record.moduleIndex + 1} 节${pct}`;
  }
  if (record.activeView === 'glossary') {
    return `术语词典${pct}`;
  }
  return `课程导读${pct}`;
}

export function formatPlaylistReadingLabel(record: ReadingRecord): string {
  const prefix = record.playlistIndex && record.playlistIndex > 0 ? `第 ${record.playlistIndex} 集 · ` : '';
  return `${prefix}${formatReadingPositionLabel(record)}`;
}
