import { Navigate, Route, Routes } from "react-router";
import { useState } from "react";
import AppLayout from "./layout/AppLayout";
import NotFoundPage from "./pages/NotFoundPage";
import PlaceholderPage from "./pages/PlaceholderPage";
import { findRole, ROLES, type Role } from "./roles";

const ROLE_KEY = "staffstral.role";

/** Role saved by the switcher, or the Account Lead when nothing valid is saved. */
function savedRole(): Role {
  const saved = localStorage.getItem(ROLE_KEY);
  return ROLES.find((role) => role.id === saved)?.id ?? "account_lead";
}

/** Routes of the app and the role chosen in the demo switcher. */
export default function App() {
  // useState keeps a value between renders; React re-renders when it changes.
  // The role is also saved in the browser, so a reload keeps the same view.
  const [role, setRole] = useState<Role>(savedRole);

  function changeRole(next: Role) {
    localStorage.setItem(ROLE_KEY, next);
    setRole(next);
  }

  return (
    <Routes>
      {/* Every page renders inside the layout, in the place of its <Outlet />. */}
      <Route element={<AppLayout role={role} onRoleChange={changeRole} />}>
        <Route index element={<Navigate to={findRole(role).home} replace />} />
        <Route
          path="requests"
          element={<PlaceholderPage title="My requests" summary="Your staffing requests, their status and how much of each is staffed." />}
        />
        <Route
          path="requests/new"
          element={<PlaceholderPage title="New request" summary="Describe the need in your own words; the app turns it into lines to check." />}
        />
        <Route
          path="queue"
          element={<PlaceholderPage title="Requests" summary="Requests to clarify, to staff and to approve, by start date." />}
        />
        <Route
          path="overview"
          element={<PlaceholderPage title="Overview" summary="Staffing KPIs as of a chosen date." />}
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
