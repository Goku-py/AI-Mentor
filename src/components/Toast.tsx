import { useEffect, useState } from "react";

export interface ToastMessage {
  id: number;
  text: string;
}

let _nextId = 0;
let _globalSetToasts: ((updater: (prev: ToastMessage[]) => ToastMessage[]) => void) | null = null;

export function showToast(text: string) {
  const id = ++_nextId;
  _globalSetToasts?.((prev) => [...prev, { id, text }]);
  // One timer per toast, not one per render. The old per-item effect depended
  // on an inline onDone callback, so every new toast restarted every timer.
  setTimeout(() => {
    _globalSetToasts?.((prev) => prev.filter((t) => t.id !== id));
  }, 3000);
}

export default function ToastContainer() {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  useEffect(() => {
    _globalSetToasts = setToasts;
    return () => { _globalSetToasts = null; };
  }, []);

  return (
    <div className="toast-container" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="toast" role="status">
          {t.text}
        </div>
      ))}
    </div>
  );
}
