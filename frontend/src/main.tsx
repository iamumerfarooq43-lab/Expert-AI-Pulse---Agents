import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider, useRouteError } from "react-router";
import { Layout } from "./components/Layout";
import "./index.css";
import { NewRun } from "./pages/NewRun";
import { RunPage } from "./pages/RunPage";
import { Settings } from "./pages/Settings";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

function NotFound() {
  return (
    <div className="mx-auto max-w-3xl px-5 py-16 sm:px-10">
      <h1 className="text-2xl font-bold text-ink">This page doesn't exist.</h1>
      <Link to="/" className="mt-4 inline-block font-semibold text-signal hover:underline">
        Start a new research run
      </Link>
    </div>
  );
}

function CrashScreen() {
  const error = useRouteError();
  return (
    <div className="mx-auto max-w-3xl px-5 py-16 sm:px-10">
      <h1 className="text-2xl font-bold text-ink">This page stopped working.</h1>
      <p className="mt-3 text-ink-2">{error instanceof Error ? error.message : "An unexpected error occurred."}</p>
      <button type="button" onClick={() => window.location.reload()} className="mt-6 rounded-xl bg-ink px-5 py-2.5 font-semibold text-paper">
        Reload the page
      </button>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    errorElement: <CrashScreen />,
    children: [
      { path: "/", element: <NewRun /> },
      { path: "/runs/:id", element: <RunPage /> },
      { path: "/settings", element: <Settings /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
