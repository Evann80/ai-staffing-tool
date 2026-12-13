import { useEffect, useState } from "react";
import { matchPath, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import AppLayout from "./layout/AppLayout";
import LoadError from "./layout/LoadError";
import { useApi } from "./layout/useApi";
import DashboardPage, { type ReportPeriod } from "./pages/DashboardPage";
import NewRequestPage from "./pages/NewRequestPage";
import NotFoundPage from "./pages/NotFoundPage";
import RequestDetailPage from "./pages/RequestDetailPage";
import RequestsPage from "./pages/RequestsPage";
import WorkspacePage from "./pages/WorkspacePage";
import { demoUsers } from "./roles";
import type { Meta, User } from "./types";

const ROLE_KEY = "staffstral.role";
const LEAD_KEY = "staffstral.lead";

export default function App() {
  // The two public endpoints need no user header.
  const meta = useApi<Meta>(0, "/meta");
  const users = useApi<User[]>(0, "/users");
  const [leadId, setLeadId] = useState(() => Number(sessionStorage.getItem(LEAD_KEY)));
  // Keep the same reporting dates when switching roles to compare the effect of a booking.
  const [period, setPeriod] = useState<ReportPeriod>();
  const { pathname } = useLocation();
  const navigate = useNavigate();

  // The URL selects the role on direct links and browser Back. Remember it for "/".
  const roles = demoUsers(users.data ?? [], leadId);
  const current = roles.find((role) => matchPath(role.home + "/*", pathname))
    ?? roles.find((role) => role.id === localStorage.getItem(ROLE_KEY))
    ?? roles[0];

  useEffect(() => {
    localStorage.setItem(ROLE_KEY, current.id);
  }, [current.id]);

  function switchLead(id: number, path = "/requests") {
    sessionStorage.setItem(LEAD_KEY, String(id));
    setLeadId(id);
    navigate(path);
  }

  if (meta.error) return <LoadError message={meta.error} retry={meta.retry} />;
  if (users.error) return <LoadError message={users.error} retry={users.retry} />;
  if (!meta.data || !users.data) return <p role="status" className="p-6">Loading workspace…</p>;
  if (!current.user) {
    return <LoadError message={`No ${current.label} account is available.`} retry={users.retry} />;
  }

  const page = { userId: current.user.user_id, today: meta.data.today };
  const layout = (
    <AppLayout
      key={page.userId}
      meta={meta.data}
      roles={roles}
      current={current}
      onLeadChange={switchLead}
    />
  );

  return (
    <Routes>
      <Route element={layout}>
        <Route index element={<Navigate to={current.home} replace />} />
        <Route path="requests" element={<RequestsPage {...page} manager={false} firstName={current.user.full_name.split(" ")[0]} />} />
        <Route path="requests/new" element={<NewRequestPage {...page} />} />
        <Route path="requests/:id" element={<RequestDetailPage {...page} />} />
        <Route path="queue" element={<RequestsPage {...page} manager leads={roles.find((role) => role.id === "account_lead")?.accounts} />} />
        <Route path="queue/:id" element={<WorkspacePage {...page} />} />
        <Route path="overview" element={<DashboardPage {...page} period={period} setPeriod={setPeriod} />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
