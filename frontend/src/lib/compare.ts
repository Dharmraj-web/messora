const COMPARE_KEY = 'messora_compare_ids';
export const MAX_COMPARE_MESSES = 3;

export function getCompareIds(): string[] {
  try {
    const raw = localStorage.getItem(COMPARE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((x): x is string => typeof x === 'string').slice(0, MAX_COMPARE_MESSES);
  } catch {
    return [];
  }
}

export function setCompareIds(ids: string[]): string[] {
  const unique = Array.from(new Set(ids)).slice(0, MAX_COMPARE_MESSES);
  try {
    localStorage.setItem(COMPARE_KEY, JSON.stringify(unique));
  } catch {
    // ignore storage quota errors
  }
  window.dispatchEvent(new CustomEvent('messora-compare-change', { detail: unique }));
  return unique;
}

export function toggleCompareId(messId: string): { ids: string[]; added: boolean; limitReached: boolean } {
  const current = getCompareIds();
  if (current.includes(messId)) {
    const next = setCompareIds(current.filter((id) => id !== messId));
    return { ids: next, added: false, limitReached: false };
  }
  if (current.length >= MAX_COMPARE_MESSES) {
    return { ids: current, added: false, limitReached: true };
  }
  const next = setCompareIds([...current, messId]);
  return { ids: next, added: true, limitReached: false };
}
