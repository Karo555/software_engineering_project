type IconName = "notes" | "graph" | "chat" | "lock" | "plus";
const paths: Record<IconName, string> = {
  notes: "M6 3h12v18H6z M9 7h6 M9 11h6 M9 15h4",
  graph:
    "M8 6h8 M6 8l5 10 M18 8l-5 10 M8 5a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M20 5a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M14 20a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
  chat: "M4 4h16v13H9l-5 4z M8 8h8 M8 12h5",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
  plus: "M12 5v14 M5 12h14",
};
export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}
