
import { betterAuth } from "better-auth";
import { prismaAdapter } from "better-auth/adapters/prisma";
import { PrismaClient } from "@/lib/generated/prisma";
import { resolveAuthSecret } from "@/lib/auth-secret";

const prisma = new PrismaClient();

export const auth = betterAuth({
  // Throws in production when no private signing secret is configured.
  secret: resolveAuthSecret(),
  database: prismaAdapter(prisma, {
    provider: "postgresql",
  }),
  emailAndPassword: {
    enabled: true,
  },
});
