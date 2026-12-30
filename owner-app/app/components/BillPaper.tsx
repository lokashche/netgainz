"use client";

import { useEffect, useRef, useState } from "react";
import { call } from "@/lib/orders";

const A4 = 794;

/** The invoice as the customer will see it: a sheet of paper, scaled to the space. */
export default function BillPaper({
  order,
  note,
  stamp,
  frame,
}: {
  order: string;
  /** One of its credit notes, in place of the bill. */
  note?: string;
  /** Changes when money is taken, so the paper is read again. */
  stamp: number;
  frame?: React.RefObject<HTMLIFrameElement | null>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scale, setScale] = useState(1);
  const [height, setHeight] = useState(1123);

  useEffect(() => {
    let alive = true;
    void call<string>(`/api/bills/html?name=${encodeURIComponent(order)}${note ? `&note=${encodeURIComponent(note)}` : ""}`).then((res) => {
      if (!alive) return;
      if (res.data) setHtml(res.data);
      else setError(res.error ?? null);
    });
    return () => {
      alive = false;
    };
  }, [order, note, stamp]);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => setScale(Math.min(1, entry.contentRect.width / A4)));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  return (
    <div ref={box} className="w-full max-w-[794px]">
      {error && <p className="text-sm text-[#F87171]">{error}</p>}
      {!html && !error && <p className="text-sm text-[#8A9791]">Loading…</p>}
      {html && (
        <div className="rounded-lg overflow-hidden bg-white" style={{ height: height * scale }}>
          {/* No scripts can run in it; same-origin only so this page can print and measure it. */}
          <iframe
            ref={frame}
            title="Document preview"
            sandbox="allow-same-origin allow-modals"
            srcDoc={html}
            scrolling="no"
            onLoad={(e) =>
              setHeight(Math.max(700, e.currentTarget.contentDocument?.documentElement.scrollHeight ?? 1123))
            }
            style={{ width: A4, height, border: 0, transform: `scale(${scale})`, transformOrigin: "0 0" }}
          />
        </div>
      )}
    </div>
  );
}
