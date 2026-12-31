This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Setup

1. **Install dependencies:**
   ```bash
   pnpm install
   ```

2. **Configure environment:**
   ```bash
   cp .env.example .env.local
   ```
   
   Update `.env.local` with your database credentials if needed, then set the two
   server-only secrets, each generated separately with `openssl rand -base64 32`:

   - `BETTER_AUTH_SECRET` signs session cookies. In production the client refuses
     to serve auth routes when it is missing, shorter than 32 characters, left at
     Better Auth's published default or equal to `BACKEND_API_SECRET`.
     (`AUTH_SECRET` is accepted as a fallback name.)
   - `BACKEND_API_SECRET` must match the value in `backend/.env`.

3. **Setup database:**
   ```bash
   pnpm prisma generate
   pnpm prisma db push
   ```

## Travel dates

The date picker saves the selected days as `YYYY-MM-DD`. If you move the start past the selected end date, the picker clears the end date so you can choose a new one. Saved plans and daily itineraries show these calendar dates in every time zone. Older timestamps retain their original behavior, and flexible dates stay as text.

## Checks

```bash
node --test test/*.mjs      # date, route and auth regressions, no install needed (Node 24+)
pnpm lint && pnpm exec tsc --noEmit
pnpm build
```

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

The client needs NEXT_PUBLIC_BASE_URL, BACKEND_API_URL, BACKEND_API_SECRET and BETTER_AUTH_SECRET. Keep the latter three server-side. Set the same BACKEND_API_SECRET in the backend; BETTER_AUTH_SECRET belongs to the client only and must be a different value. Users must sign in to create, view, retry or delete their own plans.
