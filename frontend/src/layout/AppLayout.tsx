import { useEffect, useState } from "react";
import { Outlet, useLocation, useOutletContext } from "react-router";
import Header, { type HeaderProps } from "./Header";
import type { User } from "../types";

type Navigation = {
  today: string;
  setOpenCount: (count: number) => void;
  setRequestLead: (user?: User) => void;
  switchLead: HeaderProps["onLeadChange"];
};

export function useNavigation() {
  return useOutletContext<Navigation>();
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
      <main className={`mx-auto w-[92%] pb-14 ${onRequest ? "max-w-[1300px] pt-4 sm:pt-6 lg:w-[94%]" : "max-w-[1140px] pt-7 sm:w-[90%] sm:pt-10"}`}>
        <Outlet context={{ setOpenCount, setRequestLead, switchLead: props.onLeadChange, today: props.meta.today }} />
      </main>
    </div>
  );
}
