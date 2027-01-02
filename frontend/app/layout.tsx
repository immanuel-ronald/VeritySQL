import "@fontsource-variable/inter";
import "@xyflow/react/dist/style.css";
import "./globals.css";

export const metadata = { title: "VeritySQL · Analytics" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
