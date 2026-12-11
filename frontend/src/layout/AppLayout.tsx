import { Outlet, useNavigate } from "react-router";
import { findRole, type Role } from "../roles";
import Header from "./Header";
import Sidebar from "./Sidebar";

type Props = {
  role: Role;
  onRoleChange: (role: Role) => void;
};

/** Frame shared by every page: top bar, role menu, and the page itself in <Outlet />. */
export default function AppLayout({ role, onRoleChange }: Props) {
  const navigate = useNavigate();

  // Switching role also opens that role's home page, as a new user would see it.
  function switchRole(next: Role) {
    onRoleChange(next);
    navigate(findRole(next).home);
  }

  return (
    <div className="min-h-screen">
      <Header role={role} onRoleChange={switchRole} />
      <div className="flex flex-col md:flex-row">
        <Sidebar items={findRole(role).nav} />
        <main className="min-w-0 max-w-[1180px] flex-1 px-8 pt-7 pb-12">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
