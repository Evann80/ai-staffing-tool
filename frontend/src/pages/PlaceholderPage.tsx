type Props = {
  title: string;
  summary: string;
};

/** Page frame with a title and one line of context; the screens replace it one by one. */
export default function PlaceholderPage({ title, summary }: Props) {
  return (
    <div className="flex flex-col gap-5">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 text-muted">{summary}</p>
      </header>
      <div className="rounded-md border border-dashed border-input bg-surface px-6 py-12 text-center text-muted">
        This screen is not built yet.
      </div>
    </div>
  );
}
