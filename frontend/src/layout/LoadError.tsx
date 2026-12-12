type Props = {
  message: string;
  retry: () => void;
};

export default function LoadError({ message, retry }: Props) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded border border-conflict-line bg-conflict-bg px-4 py-3 text-conflict">
      <span>{message}</span>
      <button type="button" className="cursor-pointer font-medium underline" onClick={retry}>
        Try again
      </button>
    </div>
  );
}
