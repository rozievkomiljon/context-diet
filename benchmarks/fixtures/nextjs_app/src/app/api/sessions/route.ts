import { verifySessionCookie } from '../../../lib/session';

export async function GET(request: Request): Promise<Response> {
  const cookie = request.headers.get('cookie') ?? '';
  const session = await verifySessionCookie(cookie);
  if (!session) {
    return Response.json({ ok: false, error: 'Unauthorized' }, { status: 401 });
  }
  return Response.json({ ok: true, session });
}
