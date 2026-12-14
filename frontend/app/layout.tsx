import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";
import SessionProvider from "@/components/auth/SessionProvider";
import BrandingProvider from "@/components/branding/BrandingProvider";
import { COOPERATIVE_NAME } from "@/lib/branding";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
});

export const metadata: Metadata = {
  applicationName: COOPERATIVE_NAME,
  title: {
    default: `${COOPERATIVE_NAME} Manager`,
    template: `%s · ${COOPERATIVE_NAME} Manager`,
  },
  description: "Cooperative society member, loan, and deduction management",
  icons: {
    // Resolved per request so the tab follows the logo uploaded in Settings;
    // the route falls back to the static Koperra icon.
    icon: [{ url: "/api/favicon" }],
    // Resolve the icon per request so new installs receive the seasonal K
    // while an uploaded cooperative logo continues to take precedence.
    apple: [{ url: "/api/apple-icon" }],
  },
};

export const viewport: Viewport = {
  themeColor: "#082b59",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={inter.variable}>
      <body>
        <BrandingProvider>
          <SessionProvider>{children}</SessionProvider>
        </BrandingProvider>
      </body>
    </html>
  );
}
