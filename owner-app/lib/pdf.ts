"use client";

import { useCallback, useEffect, useState } from "react";

/** A document's PDF, fetched ahead of the tap: a phone only opens its share list if
 *  nothing slow happens in between. ``url`` is null while there is nothing to send. */
export function usePdf(url: string | null, number: string | null, noun: string) {
  const [stamp, setStamp] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (!url || !number) return;
    let alive = true;
    void fetch(url, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error((await res.json().catch(() => null))?.error);
        const blob = await res.blob();
        if (alive) setFile(new File([blob], `${number.replaceAll("/", "-")}.pdf`, { type: "application/pdf" }));
      })
      .catch((e: Error) => {
        if (alive) setFailed(e.message || `The ${noun} PDF could not be created.`);
      });
    return () => {
      alive = false;
    };
  }, [url, number, noun, stamp]);

  /** The document changed, or the last try failed: make the file again. */
  const again = useCallback(() => {
    setFile(null);
    setFailed(null);
    setProblem(null);
    setStamp((n) => n + 1);
  }, []);

  const canShare = !!file && typeof navigator !== "undefined" && !!navigator.canShare?.({ files: [file] });

  function download() {
    if (!file) return;
    const address = URL.createObjectURL(file);
    const a = document.createElement("a");
    a.href = address;
    a.download = file.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(address), 10_000);
  }
  async function send() {
    setProblem(null);
    if (failed) return again();
    if (!file) return;
    if (!canShare) return download();
    try {
      await navigator.share({ files: [file], title: `${noun[0].toUpperCase()}${noun.slice(1)} ${number}` });
    } catch (e) {
      // Closing the share list is not a problem worth a message.
      if ((e as Error).name !== "AbortError") setProblem(`Sharing is not available. Download the ${noun} instead.`);
    }
  }

  return {
    /** Changes when the document does, so a page showing it is read again. */
    stamp,
    file,
    again,
    download,
    send,
    problem: problem ?? failed,
    /** Nothing to press yet. */
    waiting: !file && !failed,
    label: failed ? `Retry ${noun} PDF` : !file ? "Preparing…" : canShare ? `Share ${noun}` : `Download ${noun}`,
  };
}
