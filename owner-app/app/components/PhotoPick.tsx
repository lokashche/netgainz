"use client";

import { useState } from "react";

const UNREADABLE = "That file is not a picture we can use. Choose a photo (JPG or PNG).";

/** Made small on the phone, so it goes up quickly on a weak connection. */
async function shrink(file: File, side: number, seeThrough: boolean): Promise<string> {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  const by = Math.min(1, side / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * by));
  canvas.height = Math.max(1, Math.round(picture.height * by));
  const pen = canvas.getContext("2d");
  if (!pen) throw new Error("no canvas");
  if (!seeThrough) {
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, canvas.width, canvas.height);
  }
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return seeThrough ? canvas.toDataURL("image/png") : canvas.toDataURL("image/jpeg", 0.82);
}

/** Take a photo or choose one. ``picture`` is an address or a photo just taken. */
export default function PhotoPick({
  picture,
  what = "photo",
  logo = false,
  busy = false,
  onPick,
  onRemove,
}: {
  picture?: string | null;
  what?: string;
  /** Kept whole on white, and see-through where it is. */
  logo?: boolean;
  busy?: boolean;
  onPick: (data: string) => void;
  onRemove?: () => void;
}) {
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const waiting = busy || reading;

  async function choose(file: File | undefined) {
    if (!file) return;
    setReading(true);
    setError(null);
    try {
      onPick(await shrink(file, logo ? 600 : 720, logo));
    } catch {
      setError(UNREADABLE);
    }
    setReading(false);
  }

  return (
    <div>
      <div className="flex items-center gap-3">
        <label
          className={`relative flex items-center gap-3 min-h-[56px] cursor-pointer text-[15px] text-[#34D399] focus-within:outline focus-within:outline-2 focus-within:outline-[#34D399] rounded-xl ${waiting ? "opacity-60" : ""}`}
        >
          <span
            className={`grid place-items-center overflow-hidden rounded-xl shrink-0 ${logo ? "w-[120px] h-16" : "w-16 h-16"} ${picture ? (logo ? "bg-white" : "") : "border border-dashed border-[#4A5851]"}`}
          >
            {picture ? (
              // eslint-disable-next-line @next/next/no-img-element -- already small, and private to this login
              <img src={picture} alt="" className={`w-full h-full ${logo ? "object-contain p-1" : "object-cover"}`} />
            ) : (
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M4 8h3l2-3h6l2 3h3v11H4z" />
                <circle cx="12" cy="13" r="3.5" />
              </svg>
            )}
          </span>
          {waiting ? "Saving…" : `${picture ? "Change" : "Add"} ${what}`}
          <input
            type="file"
            accept="image/*"
            className="sr-only"
            disabled={waiting}
            onChange={(e) => {
              void choose(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
        {picture && onRemove && !waiting && (
          <button type="button" onClick={onRemove} className="ml-auto min-h-[44px] px-2 text-[15px] text-[#9CAAA4] hover:text-[#E6EDEA]">
            Remove
          </button>
        )}
      </div>
      {error && <p role="alert" className="mt-1.5 text-sm text-[#FCA5A5]">{error}</p>}
    </div>
  );
}
