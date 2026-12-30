/** The number a UPI app, card slip, cheque or bank prints for a payment. Cash has none. */
export default function PayReference({ mode, value, onChange }: { mode: string | null; value: string; onChange: (value: string) => void }) {
  if (!mode || mode === "Cash") return null;
  return (
    <label>
      <span className="ng-label">Reference number (optional)</span>
      <input
        className="ng-input"
        value={value}
        maxLength={140}
        onChange={(e) => onChange(e.target.value)}
        placeholder={mode === "UPI" ? "UPI transaction ID" : mode === "Card" ? "Card slip number" : "UTR or cheque number"}
      />
    </label>
  );
}
