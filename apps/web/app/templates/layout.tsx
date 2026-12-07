import { appPageMetadata } from "@/lib/site";

export const metadata = appPageMetadata("Templates");

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
