const paths = {
  overview: "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z",
  tasks: "M19 4h-3.18A3 3 0 0 0 13 2h-2a3 3 0 0 0-2.82 2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm-8 0h2a1 1 0 0 1 1 1h-4a1 1 0 0 1 1-1zm-1 14-4-4 1.4-1.4 2.6 2.6 6-6L17.4 11 10 18z",
  prompts: "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm2 4v2h10V7H7zm0 4v2h10v-2H7zm0 4v2h7v-2H7z",
  memory: "M9 2a4 4 0 0 0-4 4v1a4 4 0 0 0-1 7.46V16a4 4 0 0 0 6 3.46V4a2 2 0 0 0-1-2zm6 0a2 2 0 0 0-1 2v15.46A4 4 0 0 0 20 16v-1.54A4 4 0 0 0 19 7V6a4 4 0 0 0-4-4z",
  news: "M4 4h16v16H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zm2 4v4h5V8H6zm7 0v2h5V8h-5zm0 4v2h5v-2h-5zm-7 4v2h12v-2H6z",
  mcp: "M9 2h6v2h-1v2h3a3 3 0 0 1 3 3v2h2v4h-2v2a3 3 0 0 1-3 3h-3v2h-4v-2H7a3 3 0 0 1-3-3v-2H2v-4h2V9a3 3 0 0 1 3-3h3V4H9V2zm-2 8v6h10v-6H7z",
  settings: "M19.4 13a7.8 7.8 0 0 0 0-2l2-1.5-2-3.5-2.4 1a8 8 0 0 0-1.7-1L15 3H9l-.3 3a8 8 0 0 0-1.7 1l-2.4-1-2 3.5 2 1.5a7.8 7.8 0 0 0 0 2l-2 1.5 2 3.5 2.4-1a8 8 0 0 0 1.7 1L9 21h6l.3-3a8 8 0 0 0 1.7-1l2.4 1 2-3.5-2-1.5zM12 15a3 3 0 1 1 0-6 3 3 0 0 1 0 6z",
  help: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 17h-2v-2h2v2zm2.1-7.75-.9.92C13.48 12.9 13 13.5 13 15h-2v-.5c0-1.1.48-2.1 1.2-2.83l1.24-1.26a2 2 0 1 0-3.42-1.41H8a4 4 0 1 1 7.1 2.25z",
} as const;

export function Icon({name}: {name: keyof typeof paths}) {
  return <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d={paths[name]} /></svg>;
}
