import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { ErrorBoundary, Layout, Loading } from "./components/ui";
import Home from "./pages/Home";

const Prepare = lazy(() => import("./pages/Prepare"));
const Workspace = lazy(() => import("./pages/Workspace"));
const ItemPage = lazy(() => import("./pages/ItemPage"));
const NodePage = lazy(() => import("./pages/NodePage"));
const Library = lazy(() => import("./pages/Library"));
const Evaluate = lazy(() => import("./pages/Evaluate"));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage"));
const ReportPage = lazy(() => import("./pages/ReportPage"));
const NotFound = lazy(() => import("./pages/NotFound"));

export default function App() {
  return (
    <Layout>
      <ErrorBoundary>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/prepare" element={<Prepare />} />
            <Route path="/drafts/:id" element={<Workspace kind="draft" />} />
            <Route path="/drafts/:id/items/:key" element={<ItemPage kind="draft" />} />
            <Route path="/drafts/:id/nodes/:key" element={<NodePage kind="draft" />} />
            <Route path="/library" element={<Library />} />
            <Route path="/library/:id" element={<Workspace kind="pack" />} />
            <Route path="/library/:id/items/:key" element={<ItemPage kind="pack" />} />
            <Route path="/library/:id/nodes/:key" element={<NodePage kind="pack" />} />
            <Route path="/evaluate" element={<Evaluate />} />
            <Route path="/evaluations/:id" element={<EvaluationPage />} />
            <Route path="/reports/:id" element={<ReportPage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </Layout>
  );
}
