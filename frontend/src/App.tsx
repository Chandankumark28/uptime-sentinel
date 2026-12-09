import { Link, Route, Routes } from "react-router-dom";
import { Compass } from "lucide-react";
import { Layout } from "./components/Layout";
import { EmptyState } from "./components/ui";
import Overview from "./pages/Overview";
import Websites from "./pages/Websites";
import WebsiteDetail from "./pages/WebsiteDetail";
import SSL from "./pages/SSL";
import Incidents from "./pages/Incidents";
import IncidentDetail from "./pages/IncidentDetail";
import Alerts from "./pages/Alerts";
import Logs from "./pages/Logs";
import Analytics from "./pages/Analytics";
import Infrastructure from "./pages/Infrastructure";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/websites" element={<Websites />} />
        <Route path="/websites/:id" element={<WebsiteDetail />} />
        <Route path="/ssl" element={<SSL />} />
        <Route path="/incidents" element={<Incidents />} />
        <Route path="/incidents/:id" element={<IncidentDetail />} />
        <Route path="/alerts" element={<Alerts />} />
        <Route path="/logs" element={<Logs />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/infrastructure" element={<Infrastructure />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={
          <EmptyState icon={Compass} title="Page not found" description="That page does not exist."
            action={<Link to="/" className="text-brand-400 hover:underline">Back to overview</Link>} />
        } />
      </Routes>
    </Layout>
  );
}
