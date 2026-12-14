import type { User } from "./types";

export type Role = User["role"];

type RoleConfig = {
  id: Role;
  label: string;
  defaultName: string;
  home: string;
  section: string;
};

export type DemoRole = RoleConfig & { accounts: User[]; user?: User };

export type DemoRequest = {
  id: string;
  ownerId?: number;
  source: Role;
  search: string;
};

export const ROLES: RoleConfig[] = [
  {
    id: "account_lead",
    label: "Account Lead",
    defaultName: "Claire Vasseur",
    home: "/requests",
    section: "My requests",
  },
  {
    id: "staffing_manager",
    label: "Staffing Manager",
    defaultName: "Sofia Lindqvist",
    home: "/queue",
    section: "Requests",
  },
  {
    id: "leadership",
    label: "Leadership",
    defaultName: "Marc Aubry",
    home: "/overview",
    section: "Overview",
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

/** Keep the current request open when switching between Account Lead and Staffing Manager in the demo. */
export function demoDestination(role: DemoRole, current: Role, request?: DemoRequest) {
  if (!request) return { person: role.user, to: role.home, requestId: undefined };
  if (role.id === "staffing_manager" && current !== "staffing_manager") {
    return { person: role.user, to: `/queue/${request.id}${request.search}`, requestId: request.id };
  }
  if (role.id === "account_lead" && current !== "account_lead") {
    const owner = role.accounts.find((a) => a.user_id === request.ownerId) ?? role.user;
    return { person: owner, to: `/requests/${request.id}`, requestId: request.id };
  }
  return { person: role.user, to: role.home, requestId: undefined };
}
