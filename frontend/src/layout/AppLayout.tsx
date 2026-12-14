import { useEffect, useState } from "react";
import { Outlet, useLocation, useOutletContext } from "react-router";
import type { User } from "../types";
import Header, { type HeaderProps } from "./Header";

type NavigationContext = {
  setOpenCount: (count?: number) => void;
  setRequestLead: (lead?: User) => void;
};

export function useNavigation() {
  return useOutletContext<NavigationContext>();
}

export default function AppLayout(props: HeaderProps) {
  const { pathname } = useLocation();
  const onRequest = /^\/(requests|queue)\/\d+\/?$/.test(pathname);
  const [openCount, setOpenCount] = useState<number>();
  const [requestLead, setRequestLead] = useState<User>();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className="min-h-screen">
      <Header {...props} openCount={openCount} requestLead={requestLead} />
      <main
        key={pathname}
        className={`anim-screen mx-auto w-[92%] pt-6 pb-14 sm:pt-8 ${onRequest ? "max-w-[1280px] lg:w-[94%]" : "max-w-[1160px] sm:w-[90%]"}`}
      >
        <Outlet context={{ setOpenCount, setRequestLead } satisfies NavigationContext} />
      </main>
    </div>
  );
}
