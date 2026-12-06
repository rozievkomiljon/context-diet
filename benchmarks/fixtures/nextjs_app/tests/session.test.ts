import { verifySessionCookie } from '../src/lib/session';

export async function testVerifySession(): Promise<boolean> {
  const result = await verifySessionCookie('invalid');
  return result === null;
}
