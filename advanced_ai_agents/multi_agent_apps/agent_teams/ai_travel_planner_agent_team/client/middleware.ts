import { NextRequest, NextResponse } from 'next/server';

export async function middleware(request: NextRequest) {
  const response = await fetch(new URL('/api/auth/get-session', process.env.NEXT_PUBLIC_BASE_URL || 'http://localhost:3000'), {
    headers: { cookie: request.headers.get('cookie') || '' },
    cache: 'no-store',
    redirect: 'error',
  });
  if (!response.ok || !(await response.json())?.user?.id) {
    return NextResponse.redirect(new URL('/auth', request.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ['/plans', '/plan/:path*'] };
