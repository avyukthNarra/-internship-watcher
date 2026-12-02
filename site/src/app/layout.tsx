import type { Metadata } from "next";
import { cookies } from "next/headers";
import { Inter, JetBrains_Mono } from "next/font/google";
import { createClient } from "@/lib/supabase/server";
import { PAGE_TITLE, TAGLINE } from "@/lib/brand";
import { Header } from "@/components/shell/header";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-inter", display: "swap" });
const mono = JetBrains_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-jetbrains", display: "swap" });

export const metadata: Metadata = { title: PAGE_TITLE, description: `New CS and engineering internships, ${TAGLINE}.` };

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const theme = (await cookies()).get("theme")?.value === "light" ? "light" : "dark";
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  const viewer = user ? { name: String(user.user_metadata?.full_name ?? user.user_metadata?.name ?? user.email ?? "Account"), email: user.email ?? "" } : null;
  return <html lang="en" data-theme={theme} className={`${inter.variable} ${mono.variable}`}>
    <body>
      <Header user={viewer} theme={theme} />
      <main>{children}</main>
    </body>
  </html>;
}
