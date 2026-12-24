import { Suspense, type ReactNode } from "react";
import { lazyForDeploy } from "@/lib/newDeploy";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, useLocation } from "react-router";
import { LoadingState } from "@/components/ui/LoadingState";
import DashboardLayout from "@/components/DashboardLayout";
import { ResearchProvider } from "@/components/ResearchProvider";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import Dashboard from "@/pages/Dashboard";
import Landing from "@/pages/Landing";
import { IS_GH_PAGES_MODE, BASE_PATH } from "@/lib/config";
import { ROUTES } from "@/lib/routes";
import { shouldRetryQuery } from "@/lib/queryRetry";

// Route-level code splitting: each page ships as its own chunk and loads on navigation.
const QuarterlyTrends = lazyForDeploy(() => import("@/pages/QuarterlyTrends"));
const StrategyPerformance = lazyForDeploy(() => import("@/pages/StrategyPerformance"));
const FundRanking = lazyForDeploy(() => import("@/pages/FundRanking"));
const FundPortfolio = lazyForDeploy(() => import("@/pages/FundPortfolio"));
const StockAnalysis = lazyForDeploy(() => import("@/pages/StockAnalysis"));
const StockBrowser = lazyForDeploy(() => import("@/pages/StockBrowser"));
const AIRanking = lazyForDeploy(() => import("@/pages/AIRanking"));
const AIDueDiligence = lazyForDeploy(() => import("@/pages/AIDueDiligence"));
const AISettings = lazyForDeploy(() => import("@/pages/AISettings"));
const Learn = lazyForDeploy(() => import("@/pages/Learn"));
const About = lazyForDeploy(() => import("@/pages/About"));
const FundsConfig = lazyForDeploy(() => import("@/pages/FundsConfig"));
const DatabasePage = lazyForDeploy(() => import("@/pages/DatabasePage"));
const NotFound = lazyForDeploy(() => import("@/pages/NotFound"));

// Retry only transient CSV/API failures (see shouldRetryQuery) and treat data
// as fresh for a minute so rapid navigation doesn't refetch the CSV database.
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: shouldRetryQuery,
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 10000),
      staleTime: 60_000,
    },
  },
});

const RouteFallback = () => <LoadingState message="Loading screen" />;

// Must live inside BrowserRouter: keys the boundary on the pathname so
// navigating away from a crashed page recovers automatically.
const RoutedErrorBoundary = ({ children }: { children: ReactNode }) => {
  const location = useLocation();
  return <ErrorBoundary resetKey={location.pathname}>{children}</ErrorBoundary>;
};

const App = () => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <Toaster />
      <BrowserRouter basename={BASE_PATH || "/"}>
        <ResearchProvider>
          <DashboardLayout>
            <RoutedErrorBoundary>
              <Suspense fallback={<RouteFallback />}>
                <Routes>
                  {/* Home / landing — inside the shell so the sidebar persists */}
                  <Route path={ROUTES.home} element={<Landing />} />

                  {/* Core analysis routes — always available */}
                  <Route path={ROUTES.latest} element={<Dashboard />} />
                  <Route path={ROUTES.quarterly} element={<QuarterlyTrends />} />
                  <Route path={ROUTES.strategyPerformance} element={<StrategyPerformance />} />
                  <Route path={ROUTES.fundRanking} element={<FundRanking />} />
                  <Route path={ROUTES.funds} element={<FundPortfolio />} />
                  <Route path={`${ROUTES.funds}/:fundId`} element={<FundPortfolio />} />
                  <Route path={ROUTES.stocks} element={<StockBrowser />} />
                  <Route path={`${ROUTES.stock}/:ticker`} element={<StockAnalysis />} />

                  {/* Educational FAQ — public, available in every mode */}
                  <Route path={ROUTES.learn} element={<Learn />} />
                  <Route path={ROUTES.about} element={<About />} />

                  {/* AI routes — available but disabled in GH Pages mode */}
                  <Route path={ROUTES.aiRanking} element={<AIRanking />} />
                  <Route path={ROUTES.aiDiligence} element={<AIDueDiligence />} />

                  {/* Restricted routes — completely unreachable in GH Pages mode for security */}
                  {!IS_GH_PAGES_MODE && (
                    <>
                      <Route path={ROUTES.fundsConfig} element={<FundsConfig />} />
                      <Route path={ROUTES.aiSettings} element={<AISettings />} />
                      <Route path={ROUTES.database} element={<DatabasePage />} />
                    </>
                  )}

                  {/* 404 */}
                  <Route path="*" element={<NotFound />} />
                </Routes>
              </Suspense>
            </RoutedErrorBoundary>
          </DashboardLayout>
        </ResearchProvider>
      </BrowserRouter>
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;
