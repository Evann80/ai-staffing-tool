import type { User } from "./types";

export type Role = User["role"];

export type NavItem = {
  label: string;
  path: string;
  icon: "requests" | "new" | "queue" | "overview";
};

type RoleConfig = {
  id: Role;
  label: string;
  defaultName: string;
  home: string;
  nav: NavItem[];
};

export type DemoRole = RoleConfig & { accounts: User[]; user?: User };

export const ROLES: RoleConfig[] = [
  {
    id: "account_lead",
    label: "Account Lead",
    defaultName: "Claire Vasseur",
    home: "/requests",
    nav: [
      { label: "My requests", path: "/requests", icon: "requests" },
      { label: "New request", path: "/requests/new", icon: "new" },
    ],
  },
  {
    id: "staffing_manager",
    label: "Staffing Manager",
    defaultName: "Sofia Lindqvist",
    home: "/queue",
    nav: [{ label: "Requests", path: "/queue", icon: "queue" }],
  },
  {
    id: "leadership",
    label: "Leadership",
    defaultName: "Marc Aubry",
    home: "/overview",
    nav: [{ label: "Overview", path: "/overview", icon: "overview" }],
  },
];

/** Resolve the demo names against the current dataset. IDs can change after a reset. */
export function demoUsers(users: User[], leadId: number): DemoRole[] {
  return ROLES.map((role) => {
    const accounts = users.filter((user) => user.role === role.id);
    const selected = role.id === "account_lead" && accounts.find((user) => user.user_id === leadId);
    const user = selected || accounts.find((user) => user.full_name === role.defaultName) || accounts[0];
    return { ...role, accounts, user };
  });
}
