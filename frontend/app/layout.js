import "./globals.css";
import { I18nProvider } from "../lib/i18n";

export const metadata = {
  title: {
    default: "AUTONOMOUS AI EMPIRE — Autonomous AI Business",
    template: "%s · AUTONOMOUS AI EMPIRE",
  },
  description:
    "Owner dashboard for an autonomous digital business: ten AI agents research, build, market, sell and track money on your VPS, with a SHA-256 audit trail and Telegram reports.",
  keywords: [
    "AI agents",
    "autonomous business",
    "multi-agent",
    "AI automation",
    "Telegram bot",
    "self-hosted",
    "empire",
  ],
  applicationName: "AUTONOMOUS AI EMPIRE",
  openGraph: {
    title: "AUTONOMOUS AI EMPIRE",
    description:
      "Ten AI agents that research, build, market and sell digital products on your VPS. You keep final control of money.",
    type: "website",
    siteName: "AUTONOMOUS AI EMPIRE",
  },
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" dir="ltr">
      <body>
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
