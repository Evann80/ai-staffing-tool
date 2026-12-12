import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router";
import Header, { type HeaderProps } from "./Header";
import Sidebar from "./Sidebar";

export default function AppLayout(props: HeaderProps) {
  const { pathname } = useLocation();
  const [openCount, setOpenCount] = useState<number>();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className="min-h-screen">
      <Header {...props} />
      <div className="flex flex-col md:flex-row">
        <Sidebar items={props.current.nav} openCount={openCount} />
        <main className={`min-w-0 flex-1 px-4 pt-3 pb-12 sm:px-8 md:pt-7 ${pathname === "/requests/new" ? "max-w-[1064px]" : "max-w-[1244px]"}`}>
          {/* The queue shares its count with the menu without a second request. */}
          <Outlet context={setOpenCount} />
        </main>
      </div>
    </div>
  );
}
