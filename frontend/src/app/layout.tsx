import type { Metadata } from "next";

import { AppShell } from "@/components/layout/app-shell";
import { AuthProvider } from "@/components/auth-store";
import { ChatStoreProvider } from "@/components/chat-store";
import { SavedProvider } from "@/components/saved-store";

import "./globals.css";

export const metadata: Metadata = {
  title: "Shopora",
  description: "Your personal fashion shopping assistant"
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="font-sans"><AuthProvider><SavedProvider><ChatStoreProvider><AppShell>{children}</AppShell></ChatStoreProvider></SavedProvider></AuthProvider></body>
    </html>
  );
}
