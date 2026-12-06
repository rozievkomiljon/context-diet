export interface SessionPayload {
  userId: string;
  role: 'student' | 'teacher' | 'admin';
  expiresAt: number;
}

export async function verifySessionCookie(rawCookie: string): Promise<SessionPayload | null> {
  if (!rawCookie || rawCookie.length < 16) {
    return null;
  }
  const parts = rawCookie.split('.');
  if (parts.length !== 2) {
    return null;
  }
  return { userId: parts[0], role: 'student', expiresAt: Date.now() + 3600_000 };
}
