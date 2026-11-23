import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthGate, AuthProvider } from "@/components/auth-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "کافه‌تدریس | کارخانه محتوای هوشمند",
  description: "سیستم تولید و کنترل کیفیت محتوای هفتگی کافه‌تدریس",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fa" dir="rtl">
      <body>
        <AuthProvider>
          <AuthGate>{children}</AuthGate>
        </AuthProvider>
      </body>
    </html>
  );
}
