"use client";

import { useEffect, useRef, useState } from "react";
import { call } from "@/lib/orders";

const A4 = 794;
const TALL = 1120;

/** How tall its pages are together; nothing while the paper is hidden. */
const pages = (paper?: HTMLIFrameElement | null) => paper?.contentDocument?.body?.offsetHeight;

/** An invoice, credit note or estimate as the customer will see it: the same A4 pages as
 *  the PDF and the printer, scaled to the space. */
export default function BillPaper({
  src,
  stamp,
  frame,
}: {
  /** Where the page is read from. */
  src: string;
  /** Changes when money is taken, so the paper is read again. */
  stamp: number;
  frame?: React.RefObject<HTMLIFrameElement | null>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scale, setScale] = useState(1);
  const [height, setHeight] = useState(TALL);

  useEffect(() => {
    let alive = true;
    void call<string>(src).then((res) => {
      if (!alive) return;
      if (res.data) setHtml(res.data);
      else setError(res.error ?? null);
    });
    return () => {
      alive = false;
    };
  }, [src, stamp]);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => {
      setScale(Math.min(1, entry.contentRect.width / A4));
      setHeight((was) => pages(entry.target.querySelector("iframe")) || was);
    });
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
            onLoad={(e) => setHeight(pages(e.currentTarget) || TALL)}
            style={{ width: A4, height, border: 0, transform: `scale(${scale})`, transformOrigin: "0 0" }}
          />
        </div>
      )}
    </div>
  );
}
