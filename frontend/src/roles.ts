// The three roles of the app, with the same names as `users.role` in the database.
// The demo switcher picks one; the API, not the front, decides what each role may do.

export type Role = "account_lead" | "staffing_manager" | "leadership";

export type NavItem = {
  label: string;
  path: string;
  icon: "requests" | "new" | "queue" | "overview";
};

export const ROLES: { id: Role; label: string; home: string; nav: NavItem[] }[] = [
  {
    id: "account_lead",
    label: "Account Lead",
    home: "/requests",
    nav: [
      { label: "My requests", path: "/requests", icon: "requests" },
      { label: "New request", path: "/requests/new", icon: "new" },
    ],
  },
  {
    id: "staffing_manager",
    label: "Staffing Manager",
    home: "/queue",
    nav: [{ label: "Requests", path: "/queue", icon: "queue" }],
  },
  {
    id: "leadership",
    label: "Leadership",
    home: "/overview",
    nav: [{ label: "Overview", path: "/overview", icon: "overview" }],
  },
];

export function findRole(id: Role) {
  return ROLES.find((role) => role.id === id) ?? ROLES[0];
}
