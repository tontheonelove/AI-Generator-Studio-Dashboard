import type { Metadata } from 'next';
import Script from 'next/script';
import { ThemeProvider } from 'next-themes';
import './globals.css';
import { Sidebar } from '@/components/studio/sidebar';
import { Header } from '@/components/studio/header';

export const metadata: Metadata = { 
  title: 'AI-Generation Studio 🚀',
  description: 'Professional AI generation platform',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* ป้องกัน flash เมื่อสลับ theme (รองรับทั้ง 5 themes) */}
        <Script
          id="theme-init"
          strategy="beforeInteractive"
          dangerouslySetInnerHTML={{
            __html: `
              try {
                var t = localStorage.getItem('theme') || 'dark';
                if (['light','dark','midnight','ocean','sunset'].indexOf(t) === -1) t = 'dark';
                var el = document.documentElement;
                el.classList.remove('light', 'dark', 'midnight', 'ocean', 'sunset');
                el.classList.add(t);
              } catch (e) {}
            `,
          }}
        />
      </head>
      <body className="min-h-screen bg-slate-50 text-foreground antialiased dark:bg-slate-950">
        <ThemeProvider
          attribute="class"
          themes={['light', 'dark', 'midnight', 'ocean', 'sunset']}
          defaultTheme="dark"
          enableSystem={false}
          storageKey="theme"
        >
          <div className="flex min-h-screen">
            <Sidebar />
            <div className="flex flex-1 flex-col">
              <Header />
              <main className="flex-1 p-4 md:p-6">{children}</main>
            </div>
          </div>
        </ThemeProvider>
      </body>
    </html>
  );
}