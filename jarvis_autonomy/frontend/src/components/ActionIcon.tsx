const paths = {
  ai: "M12 2l1.6 5.2L19 9l-5.4 1.8L12 16l-1.6-5.2L5 9l5.4-1.8L12 2zm7 11 .9 2.6L22.5 16.5l-2.6.9L19 20l-.9-2.6-2.6-.9 2.6-.9L19 13zM5 14l.8 2.2L8 17l-2.2.8L5 20l-.8-2.2L2 17l2.2-.8L5 14z",
  close: "M18.3 5.7 17 4.4l-5 5-5-5-1.3 1.3 5 5-5 5L7 17l5-5 5 5 1.3-1.3-5-5z",
  play: "M8 5v14l11-7z",
  history: "M13 3a9 9 0 1 1-8.94 10H2l3-3 3 3H6.08A7 7 0 1 0 13 5a6.9 6.9 0 0 0-5.4 2.55L6.2 6.13A8.95 8.95 0 0 1 13 3zm-1 4h2v5.4l3.1 1.86-1.03 1.71L12 13.5V7z",
  edit: "M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z",
  delete: "M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
  star: "M12 17.27 18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
  check: "M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z",
  power: "M13 3h-2v10h2V3zm4.83 2.17-1.42 1.42A7 7 0 1 1 7.6 6.6L6.17 5.17a9 9 0 1 0 11.66 0z",
  add: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6z",
  refresh: "M17.65 6.35A7.95 7.95 0 0 0 12 4a8 8 0 1 0 7.75 10h-2.1A6 6 0 1 1 12 6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z",
  import: "M5 20h14v-2H5v2zM11 3h2v8h3l-4 4-4-4h3V3z",
  export: "M5 20h14v-2H5v2zM11 16h2V8h3l-4-4-4 4h3v8z",
} as const;
export function ActionIcon({name}: {name: keyof typeof paths}) {
  return <svg className="action-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d={paths[name]} fill="currentColor" /></svg>;
}
