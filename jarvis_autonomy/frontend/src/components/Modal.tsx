import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLanguage } from "../i18n/Language";
import { createPortal } from "react-dom";

const FooterContext = createContext<HTMLElement | null>(null);

export function ModalFooter({children}: {children: ReactNode}) {
  const footer = useContext(FooterContext);
  return footer ? createPortal(children, footer) : null;
}

export function Modal({title, onClose, children}: {title: string; onClose: () => void; children: ReactNode}) {
  const language = useLanguage();
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [footer, setFooter] = useState<HTMLElement | null>(null);
  useEffect(() => { const dialog = ref.current; dialog?.showModal(); return () => dialog?.close(); }, []);
  return createPortal(<dialog ref={ref} className="app-modal" aria-labelledby={titleId} onCancel={event => {event.preventDefault(); onClose();}}>
    <header className="section-head"><h2 id={titleId}>{title}</h2><button type="button" aria-label={language === "pt-BR" ? "Fechar" : "Close"} onClick={onClose}>×</button></header>
    <FooterContext.Provider value={footer}><div className="modal-body">{children}</div><footer ref={setFooter} className="modal-footer actions" /></FooterContext.Provider>
  </dialog>, document.body);
}
