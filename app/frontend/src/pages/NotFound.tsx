import { useLocation, Link } from "react-router";
import { useEffect } from "react";
import { BarChart3, FileText, Home, LineChart, Wallet, type LucideIcon } from "lucide-react";

import { Panel } from "@/components/ui/Panel";
import { PageHeader } from "@/components/ui/PageHeader";
import { usePageMeta, pageTitle } from "@/hooks/usePageMeta";
import { ROUTES } from "@/lib/routes";
import { canonicalUrl } from "@/lib/seo";

const RECOVERY: { label: string; path: string; icon: LucideIcon }[] = [
  { label: "Latest Filings", path: ROUTES.latest, icon: FileText },
  { label: "Quarterly Trends", path: ROUTES.quarterly, icon: BarChart3 },
  { label: "Stocks", path: ROUTES.stocks, icon: LineChart },
  { label: "Fund Portfolios", path: ROUTES.funds, icon: Wallet },
  { label: "Back to Home", path: ROUTES.home, icon: Home },
];

/** 404: what failed to resolve, then the routes that do. */
const NotFound = () => {
  const location = useLocation();
  const isSymbolLookup = location.pathname.startsWith(`${ROUTES.stock}/`);

  usePageMeta({
    title: pageTitle("Page not found"),
    description:
      "This address did not resolve. Jump back to the filings board, the quarterly screens or the fund portfolios.",
    canonical: canonicalUrl(location.pathname),
  });

  useEffect(() => {
    console.error("404 Error: User attempted to access non-existent route:", location.pathname);
  }, [location.pathname]);

  return (
    <div className="flex min-h-[72vh] items-center justify-center px-4 py-12">
      <div className="mx-auto w-full max-w-xl space-y-6">
        <PageHeader title="404 · Page not found" />

        <Panel title={isSymbolLookup ? "No filings for this symbol" : "Route not found"}>
          <div className="space-y-3 p-3">
            <p className="flex min-w-0 items-center gap-2">
              <span className="sr-only">Requested route:</span>
              <code className="truncate rounded-sm bg-muted px-1.5 py-0.5 text-[0.8125rem] text-foreground">
                {location.pathname}
              </code>
            </p>
            <p className="text-[0.8125rem] text-muted-foreground">
              {isSymbolLookup
                ? "Nobody on the roster holds it, or the ticker was delisted before the last 13F."
                : "The address never resolved. It may have been renamed, or the link that brought you here is stale."}
            </p>
          </div>
        </Panel>

        <nav aria-label="Recovery routes">
          <Panel title="Go to">
            <ul className="divide-y divide-border/60">
              {RECOVERY.map(({ label, path, icon: Icon }) => (
                <li key={path}>
                  <Link
                    to={path}
                    className="flex h-9 items-center gap-2 px-3 text-[0.8125rem] text-muted-foreground transition-colors duration-[120ms] hover:bg-muted hover:text-foreground hover:no-underline"
                  >
                    <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                    <span className="truncate text-foreground">{label}</span>
                    <span className="ml-auto text-muted-foreground">{path}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </nav>
      </div>
    </div>
  );
};

export default NotFound;
