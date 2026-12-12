import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router";
import Header, { type HeaderProps } from "./Header";

export default function AppLayout(props: HeaderProps) {
  const { pathname } = useLocation();
  const [openCount, setOpenCount] = useState<number>();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className="min-h-screen">
      <Header {...props} openCount={openCount} />
      <main className="mx-auto w-[92%] max-w-[1140px] pt-7 pb-14 sm:w-[90%] sm:pt-10">
        <Outlet context={setOpenCount} />
      </main>
    </div>
  );
}
