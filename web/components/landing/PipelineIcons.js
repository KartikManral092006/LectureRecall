function Icon({ children }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="28"
      height="28"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export function VideoIcon() {
  return (
    <Icon>
      <rect x="2.5" y="5" width="19" height="14" rx="2.5" />
      <path d="M10 9.2v5.6l4.8-2.8z" />
    </Icon>
  );
}

export function AudioIcon() {
  return (
    <Icon>
      <path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3" />
    </Icon>
  );
}

export function TranscriptIcon() {
  return (
    <Icon>
      <path d="M6 3.5h9l3.5 3.5v13.5H6z" />
      <path d="M9 10.5h6M9 13.5h6M9 16.5h4" />
    </Icon>
  );
}

export function MomentsIcon() {
  return (
    <Icon>
      <rect x="2.5" y="8" width="5.5" height="8" rx="1.2" />
      <rect x="9.25" y="8" width="5.5" height="8" rx="1.2" />
      <rect x="16" y="8" width="5.5" height="8" rx="1.2" />
      <path d="M12 4.5v2M12 17.5v2" />
    </Icon>
  );
}

export function SearchIcon() {
  return (
    <Icon>
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="M15 15l5 5M8 10.5h5" />
    </Icon>
  );
}

export function AnswerIcon() {
  return (
    <Icon>
      <path d="M4 5.5h16v10H10l-4.5 3.5v-3.5H4z" />
      <path d="M8.5 10.5l2.2 2.2 4.3-4.4" />
    </Icon>
  );
}

export function BoundaryIcon() {
  return (
    <Icon>
      <path d="M12 3l7.5 3v5.5c0 4.5-3.2 8-7.5 9.5-4.3-1.5-7.5-5-7.5-9.5V6z" />
      <path d="M9 12h6" />
    </Icon>
  );
}

export function ReviewIcon() {
  return (
    <Icon>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M3 20c.6-3.4 3-5.5 6-5.5 1.6 0 3 .6 4 1.6M14.5 18l2 2 4-4.5" />
    </Icon>
  );
}
