import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthGate, AuthProvider } from "@/components/auth-provider";
import { ShellProvider } from "@/components/shell-provider";
import { ToastProvider } from "@/components/toast";
import "./globals.css";

export const metadata: Metadata = {
  title: "کافه‌تدریس | کارخانه محتوای هوشمند",
  description: "سیستم تولید و کنترل کیفیت محتوای هفتگی کافه‌تدریس",
};

// Applied before first paint so the dark theme never flashes light.
const THEME_SCRIPT = `(function(){try{var t=localStorage.getItem('cafetadris.theme');if(t!=='dark'&&t!=='light'){t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}document.documentElement.dataset.theme=t;}catch(e){}})();`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fa" dir="rtl" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <ToastProvider>
          <ShellProvider>
            <AuthProvider>
              <AuthGate>{children}</AuthGate>
            </AuthProvider>
          </ShellProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
