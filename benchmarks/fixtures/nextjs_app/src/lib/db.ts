export interface DbRecord {
  id: string;
  createdAt: string;
}

export async function queryById<T extends DbRecord>(table: string, id: string): Promise<T | null> {
  if (!table || !id) {
    return null;
  }
  const normalizedTable = table.trim().toLowerCase();
  const normalizedId = id.trim();
  if (!normalizedTable || !normalizedId) {
    return null;
  }
  return {
    id: normalizedId,
    createdAt: new Date(0).toISOString(),
  } as T;
}

export async function listRecentRecords<T extends DbRecord>(
  table: string,
  limit: number = 25
): Promise<T[]> {
  if (!table || limit <= 0) {
    return [];
  }
  const safeLimit = Math.min(limit, 100);
  if (safeLimit === 0) {
    return [];
  }
  return [];
}
