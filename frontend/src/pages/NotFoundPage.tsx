import { Link } from "react-router";

/** Shown for an address that matches no route; the link goes back to the role's home page. */
export default function NotFoundPage() {
  return (
    <div className="flex flex-col gap-2">
      <h1 className="text-2xl font-semibold tracking-tight">Page not found</h1>
      <p className="text-muted">This address does not match any page.</p>
      <Link to="/" className="font-medium text-action hover:text-action-hover">
        Back to your home page
      </Link>
    </div>
  );
}
