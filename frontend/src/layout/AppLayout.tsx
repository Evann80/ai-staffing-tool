import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router";
import Header, { type HeaderProps } from "./Header";

export default function AppLayout(props: HeaderProps) {
  const { pathname } = useLocation();
  const onRequest = /^\/(requests|queue)\/\d+\/?$/.test(pathname);
  const [openCount, setOpenCount] = useState<number>();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className="min-h-screen">
      <Header {...props} openCount={openCount} />
      <main className={`mx-auto w-[92%] pt-7 pb-14 sm:pt-10 ${onRequest ? "max-w-[1300px] lg:w-[94%]" : "max-w-[1140px] sm:w-[90%]"}`}>
        <Outlet context={setOpenCount} />
      </main>
    </div>
  );
}
