import "./styles.css";
import "./i18n";

import { isApiError } from "@gnango/api-client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";

import { AuthProvider, useAuth } from "@/auth/auth";
import { ToastProvider } from "@/components/toast";
import { PageLoader } from "@/components/ui";
import { makeRouter } from "@/router";
import { ShopProvider } from "@/shop";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // 4xx are answers, not outages: retrying them only delays the error message
      retry: (count, error) => !(isApiError(error) && error.status < 500) && count < 2,
    },
  },
  mutationCache: new MutationCache({
    // a version conflict means our copy is stale: reload it so the user can redo the change
    onError: (error) => {
      if (isApiError(error) && (error.status === 412 || error.code === "VERSION_CONFLICT")) void queryClient.invalidateQueries();
      if (isApiError(error) && error.code === "SHOP_SUSPENDED") void queryClient.invalidateQueries({ queryKey: ["authz"] });
    },
  }),
  queryCache: new QueryCache({
    // the shop was suspended or its plan expired meanwhile: refresh its status, the guard explains
    onError: (error) => {
      if (isApiError(error) && error.code === "SHOP_SUSPENDED") void queryClient.invalidateQueries({ queryKey: ["authz"] });
    },
  }),
});

/** The router is created after the OIDC callback has rewritten the URL, so it starts on the right page. */
function App() {
  const auth = useAuth();
  if (auth.status === "loading") return <PageLoader />;
  return (
    <ShopProvider>
      <Routed />
    </ShopProvider>
  );
}

function Routed() {
  const [router] = useState(makeRouter);
  return <RouterProvider router={router} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
